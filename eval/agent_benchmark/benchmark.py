"""E3: controlled confirmation benchmark for the maintenance agent (Hermes).

  blind <n>    on isolated stack n: delete every edition from 2027 on of the 21 conferences and tracks, then run
               the production roll-forward, so all upcoming editions are estimates without source (the starting
               point of the benchmark). Writes are logged with the actor `eval`.
  run <n>      trigger the weekly Hermes job (tasks + review queue) until the queue is empty or 3 runs are done;
               keeps the run logs and timing.
  collect <n>  save the final catalogue, the change log and the queue of stack n.
  score        compare the collected results of all stacks with the gold standard (see gold()).

Gold standard: the dates of the deleted editions that the seed catalogue (api/seed/editions.yaml, researched
2026-11-21 from official pages, with source URLs) marks as confirmed. Dates announced after that day are found by the
adjudication step in `score`: a confirmation that is not in the gold standard counts as correct only when the date
appears on the page the agent cited.

Usage: .venv/bin/python agent_benchmark/benchmark.py blind 1   (stack started with agent_benchmark/stack.sh 1 up)
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import CACHE, SEED, save, stamp  # noqa: E402

HERE = Path(__file__).resolve().parent
STATE = CACHE / "agent_benchmark"
FIRST_BLIND_YEAR = 2027
SUBMISSION = {"abstract", "paper", "arr", "commitment"}
MAX_RUNS = 3
RUN_TIMEOUT_S = 90 * 60
AGGREGATORS = ("wikicfp", "aideadlin", "conferenceindex", "easychair.org/cfp", "wikipedia.org", "ccfddl",
               "conference-service", "allconferencealert", "call4paper", "10times", "researchbib", "waset")


def stack(n: int, *args: str, check: bool = True) -> str:
    out = subprocess.run([str(HERE / "stack.sh"), str(n), *args], capture_output=True, text=True)
    if check and out.returncode != 0:
        raise RuntimeError(f"stack.sh {n} {' '.join(args)} failed: {out.stderr[-2000:]}")
    return out.stdout


def client(n: int) -> httpx.Client:
    port, token = stack(n, "port").strip(), stack(n, "token").strip()
    return httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60,
                        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})


def d_iso(v) -> str | None:
    return v.isoformat() if isinstance(v, date) else (str(v) if v else None)


# ---------------------------------------------------------------- gold standard

def gold(blinded: list[str] | None = None) -> dict:
    """Seed editions that the blinding deleted (by default those of stack 1)."""
    if blinded is None:
        blinded = json.loads((STATE / "stack1" / "blinded.json").read_text())["deleted"]
    venues = {v["id"]: v for v in yaml.safe_load((SEED / "venues.yaml").read_text())}
    out = {}
    for e in yaml.safe_load((SEED / "editions.yaml").read_text()):
        v = venues[e["venue"]]
        if v["kind"] == "journal" or f"{e['venue']}/{e['year']}" not in blinded:
            continue
        dates = [{"kind": d["kind"], "label": d.get("label") or "", "date": d_iso(d["date"]),
                  "time": d.get("time"), "tz": d.get("tz") or "AoE", "announced": d.get("status") == "confirmed"}
                 for d in e.get("dates", [])]
        out[f"{e['venue']}/{e['year']}"] = {
            "venue": e["venue"], "year": e["year"], "auto_roll": v.get("auto_roll", True),
            "start": d_iso(e.get("start")), "end": d_iso(e.get("end")),
            "start_announced": e.get("status") == "confirmed" and bool(e.get("start")),
            "source": e.get("source"), "dates": dates}
    return out


# ---------------------------------------------------------------- blind / run / collect

def blind(n: int) -> None:
    c = client(n)
    venues = c.get("/api/venues").raise_for_status().json()
    now_z = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    deleted = []
    for v in venues:
        if v["kind"] == "journal":
            continue
        for e in v["editions"]:
            # an edition is blinded when a submission deadline is still ahead; past cycles stay as history
            ahead = any(d["kind"] in SUBMISSION and d["due_utc"] >= now_z for d in e["dates"])
            if e["year"] >= FIRST_BLIND_YEAR and (ahead or not e["dates"]):
                c.delete(f"/api/venues/{v['id']}/editions/{e['year']}",
                         params={"reason": "E3 benchmark: blind catalogue"}).raise_for_status()
                deleted.append(f"{v['id']}/{e['year']}")
    projected = c.post("/api/roll-forward").raise_for_status().json()["projected"]
    queue = c.get("/api/review-queue").raise_for_status().json()
    snap = {**stamp(), "deleted": deleted, "projected": projected, "queue": queue,
            "venues": c.get("/api/venues").json()}
    d = STATE / f"stack{n}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "blinded.json").write_text(json.dumps(snap, indent=2))
    print(f"stack {n}: deleted {len(deleted)} editions, projected {len(projected)}, queue {len(queue)} entries")


def job_id(n: int, name: str = "callboard-weekly") -> str:
    out = stack(n, "exec", "hermes", "hermes", "cron", "list", "--all", check=False)
    m = re.search(r"([0-9a-f]{12}) \[\w+\]\s+Name:\s+" + re.escape(name), out)
    if not m:
        raise RuntimeError(f"no {name} job on stack {n}")
    return m[1]


def run(n: int) -> None:
    """Trigger the weekly job (synchronous: `hermes cron run` returns when the run has ended)."""
    c = client(n)
    d = STATE / f"stack{n}"
    jid = job_id(n)
    log = []
    for i in range(1, MAX_RUNS + 1):
        queue = c.get("/api/review-queue").json()
        tasks = c.get("/api/maint/tasks", params={"status": "open"}).json()
        if not queue and not tasks:
            break
        t0 = time.time()
        try:
            out = subprocess.run([str(HERE / "stack.sh"), str(n), "exec", "hermes", "hermes", "cron", "run", jid],
                                 capture_output=True, text=True, timeout=RUN_TIMEOUT_S).stdout
        except subprocess.TimeoutExpired:
            stack(n, "exec", "hermes", "hermes", "cron", "cancel", jid, check=False)
            out = "Ran now: timeout"
        status = (re.search(r"Ran now:\s*(\S+)", out) or [None, "unknown"])[1].rstrip(".")
        log.append({"run": i, "started": datetime.fromtimestamp(t0, timezone.utc).isoformat(timespec="seconds"),
                    "seconds": round(time.time() - t0), "status": status, "queue_before": len(queue),
                    "tasks_before": len(tasks)})
        print(f"stack {n} run {i}: {status} after {log[-1]['seconds']} s (queue before: {len(queue)})", flush=True)
        (d / "runs.json").write_text(json.dumps(log, indent=2))
    hist = stack(n, "exec", "hermes", "hermes", "cron", "runs", jid, "--limit", "20", check=False)
    (d / "cron_runs.txt").write_text(hist)
    print(f"stack {n}: {len(log)} runs done")


def collect(n: int) -> None:
    c = client(n)
    d = STATE / f"stack{n}"
    changes, before = [], None
    while True:
        page = c.get("/api/changes", params={"limit": 500, **({"before": before} if before else {})}).json()
        if not page:
            break
        changes += page
        before = page[-1]["id"]
        if len(page) < 500:
            break
    snap = {**stamp(), "venues": c.get("/api/venues").json(), "changes": changes,
            "queue": c.get("/api/review-queue").json(),
            "tasks": c.get("/api/maint/tasks", params={"status": "open"}).json()}
    (d / "final.json").write_text(json.dumps(snap, indent=2))
    hermes_log = stack(n, "logs", "--no-color", "hermes", check=False)
    (d / "hermes.log").write_text(hermes_log)
    print(f"stack {n}: {len(changes)} change-log entries collected")


# ---------------------------------------------------------------- scoring

_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"]


def date_patterns(iso: str) -> list[re.Pattern]:
    d = date.fromisoformat(iso)
    m, ms = _MONTHS[d.month - 1], _MONTHS[d.month - 1][:3]
    day = str(d.day)
    pats = [rf"{d.year}[-/.]0?{d.month}[-/.]0?{day}\b", rf"\b0?{day}[./]0?{d.month}[./]{d.year}",
            rf"\b{m}\.?\s+0?{day}(st|nd|rd|th)?\b", rf"\b{ms}\.?\s+0?{day}(st|nd|rd|th)?\b",
            rf"\b0?{day}(st|nd|rd|th)?\s+(of\s+)?{m}\b", rf"\b0?{day}(st|nd|rd|th)?\s+{ms}\b"]
    return [re.compile(p, re.I) for p in pats]


_page_cache: dict[str, str | None] = {}
NO_HOST = "__host_does_not_resolve__"


def page_text(url: str) -> str | None:
    if url in _page_cache:
        return _page_cache[url]
    cache = STATE / "pages"
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / (re.sub(r"[^A-Za-z0-9]+", "_", url)[:180] + ".txt")
    if f.exists():
        _page_cache[url] = f.read_text() or None
        return _page_cache[url]
    try:
        r = httpx.get(url, timeout=30, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (evaluation)"})
        text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", r.text, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"&nbsp;|&#160;", " ", text)
        text = re.sub(r"\s+", " ", text) if r.status_code < 400 else ""
    except httpx.ConnectError as e:
        # a host that does not resolve: the cited page does not exist
        text = NO_HOST if any(k in str(e).lower() for k in ("resolv", "name or service", "no address associated", "nodename")) else ""
    except Exception:
        text = ""
    f.write_text(text)
    _page_cache[url] = text or None
    return _page_cache[url]


def on_page(url: str | None, iso: str) -> bool | None:
    if not url or not url.startswith("http"):
        return None
    text = page_text(url)
    if text is None:
        return None
    if text == NO_HOST:
        return "no_host"
    return any(p.search(text) for p in date_patterns(iso))


KIND_LABELS = {"abstract": "abstract", "paper": "full paper", "arr": "arr submission", "commitment": "arr commitment",
               "rebuttal": "author response", "notification": "notification", "camera": "camera-ready", "other": "other"}


def norm_label(kind: str, label: str | None) -> str:
    """The API returns display labels ('Abstract · Cycle 1', 'ARR submission'); the seed has raw ones ('Cycle 1')."""
    lab = re.sub(r"\s*\([^)]*\)", "", (label or "")).strip().lower()
    base = KIND_LABELS.get(kind, kind)
    if lab == base:
        return ""
    if lab.startswith(base + " · "):
        return lab[len(base) + 3:]
    return lab


def final_dates(snap: dict) -> dict:
    out = {}
    for v in snap["venues"]:
        for e in v["editions"]:
            out[f"{v['id']}/{e['year']}"] = e
    return out


def last_writes(changes: list[dict]) -> dict:
    """Latest hermes write per edition (its source and reason)."""
    out = {}
    for ch in sorted(changes, key=lambda c: c["id"]):
        if ch.get("actor") == "hermes" and "/" in (ch.get("target") or ""):
            out[ch["target"]] = ch
    return out


def match(ge: dict, fe: dict | None) -> list[tuple[dict, dict | None]]:
    """Pairs (gold date, final date) by (kind, label); a kind that occurs once on both sides matches regardless of label."""
    f_by = {(fd["kind"], norm_label(fd["kind"], fd.get("label"))): fd for fd in (fe or {}).get("dates", [])}
    pairs = []
    for gd in ge["dates"]:
        fd = f_by.get((gd["kind"], norm_label(gd["kind"], gd["label"])))
        if fd is None:
            same = [x for kk, x in f_by.items() if kk[0] == gd["kind"]]
            if len(same) == 1 and sum(1 for x in ge["dates"] if x["kind"] == gd["kind"]) == 1:
                fd = same[0]
        pairs.append((gd, fd))
    return pairs


def score_stack(n: int, g: dict) -> dict:
    d = STATE / f"stack{n}"
    snap = json.loads((d / "final.json").read_text())
    runs = json.loads((d / "runs.json").read_text()) if (d / "runs.json").exists() else []
    final = final_dates(snap)
    writes = last_writes(snap["changes"])
    rows, confirmations = [], []
    for key, ge in g.items():
        fe = final.get(key)
        src = (fe or {}).get("source") or (writes.get(key) or {}).get("source")
        pairs = match(ge, fe)
        used = set()
        for gd, fd in pairs:
            if fd is not None:
                used.add(id(fd))
            row = {"edition": key, "kind": gd["kind"], "label": gd["label"], "gold": gd["date"],
                   "announced": gd["announced"], "agent": fd["date"] if fd else None,
                   "agent_status": fd["status"] if fd else "missing", "source": src}
            if gd["announced"]:
                row["class"] = ("correct" if fd["date"] == gd["date"] else "wrong_date") \
                    if row["agent_status"] == "confirmed" else "missed"
            else:
                row["class"] = "confirmed_not_in_gold" if row["agent_status"] == "confirmed" else "kept_estimated"
            row["exact_after"] = bool(fd and fd["date"] == gd["date"])
            rows.append(row)
        # every confirmed date of a blinded edition, checked against gold and the cited page
        for fd in (fe or {}).get("dates", []):
            if fd["status"] != "confirmed":
                continue
            gd = next((g_ for g_, f_ in pairs if f_ is fd), None)
            c = {"edition": key, "kind": fd["kind"], "label": fd.get("label"), "date": fd["date"], "source": src,
                 "source_has_date": on_page(src, fd["date"])}
            if gd is not None and gd["announced"]:
                c["class"] = "matches_gold" if fd["date"] == gd["date"] else "contradicts_gold"
            else:
                c["class"] = {True: "new_on_cited_page", False: "not_found_on_cited_page", None: "page_unreadable",
                              "no_host": "cited_site_does_not_exist"}[c["source_has_date"]]
            confirmations.append(c)

    hermes = [c for c in snap["changes"] if c.get("actor") == "hermes"]
    downgrades, removed = 0, 0
    for c in hermes:
        for line in c.get("lines") or []:
            if isinstance(line, str) and re.search(r"confirmed\s*→\s*estimated", line):
                downgrades += 1
            if isinstance(line, str) and line.startswith("−") and line.endswith("removed"):
                removed += 1
    cls = Counter(r["class"] for r in rows)
    ccls = Counter(c["class"] for c in confirmations)
    announced = [r for r in rows if r["announced"]]
    handled = sorted({c["target"] for c in hermes if "/" in (c.get("target") or "")})
    return {
        "stack": n, "runs": runs, "complete_runs": sum(1 for r in runs if r["status"] == "succeeded"),
        "minutes": round(sum(r["seconds"] for r in runs) / 60, 1),
        "editions_handled": handled,
        "date_classes": dict(cls), "confirmation_classes": dict(ccls),
        "announced": len(announced), "correct": cls["correct"],
        "confirmation_recall": cls["correct"] / len(announced) if announced else None,
        "confirmations": len(confirmations),
        "precision_lower_bound": (ccls["matches_gold"] + ccls["new_on_cited_page"]) / max(1, len(confirmations)),
        "contradicts_gold": ccls["contradicts_gold"],
        "exact_after_agent": sum(r["exact_after"] for r in announced),
        "hermes_writes": len(hermes),
        "writes_with_source": sum(1 for c in hermes if (c.get("source") or "").startswith("http")),
        "writes_with_reason": sum(1 for c in hermes if (c.get("reason") or "").strip()),
        "writes_citing_aggregator": sum(1 for c in hermes if any(a in (c.get("source") or "").lower() for a in AGGREGATORS)),
        "deletions": sum(1 for c in hermes if "delete" in (c.get("action") or "")),
        "downgrades": downgrades, "dates_removed": removed,
        "queue_left": len(snap["queue"]), "open_tasks_left": len(snap["tasks"]),
        "rows": rows, "confirmation_rows": confirmations,
    }


def score() -> None:
    g = gold()
    stacks = sorted(int(p.name[5:]) for p in STATE.glob("stack*") if (p / "final.json").exists())
    per = [score_stack(n, g) for n in stacks]
    blinded = json.loads((STATE / f"stack{stacks[0]}" / "blinded.json").read_text())
    proj = final_dates({"venues": blinded["venues"]})
    exact_proj, announced = 0, 0
    for key, ge in g.items():
        for gd, fd in match(ge, proj.get(key)):
            if gd["announced"]:
                announced += 1
                exact_proj += bool(fd and fd["date"] == gd["date"])
    result = {**stamp(), "gold_editions": len(g), "gold_dates": sum(len(e["dates"]) for e in g.values()),
              "gold_announced": announced, "projection_only_exact": exact_proj,
              "blinded": blinded["deleted"], "queue_at_start": len(blinded["queue"]), "stacks": per}
    save("e3_agent_benchmark.json", result)
    lines = ["# E3: agent benchmark", "",
             f"Gold: {len(g)} blinded editions, {result['gold_dates']} dates, {announced} announced on 2026-11-21. "
             f"Queue at start: {result['queue_at_start']} entries.",
             f"Projection only: {exact_proj}/{announced} announced dates exactly right.", ""]
    for s in per:
        lines.append(
            f"- stack {s['stack']}: complete runs {s['complete_runs']}/{len(s['runs'])} ({s['minutes']} min), "
            f"editions written {len(s['editions_handled'])}; recall {s['correct']}/{s['announced']}; "
            f"confirmations {s['confirmations']} {s['confirmation_classes']}; exact after {s['exact_after_agent']}/{s['announced']}; "
            f"writes {s['hermes_writes']} (source {s['writes_with_source']}, reason {s['writes_with_reason']}, "
            f"aggregator {s['writes_citing_aggregator']}, deletions {s['deletions']}, downgrades {s['downgrades']}, "
            f"dates removed {s['dates_removed']}); queue left {s['queue_left']}")
    (Path(__file__).resolve().parent.parent / "results" / "e3_agent_benchmark.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "score":
        score()
    else:
        {"blind": blind, "run": run, "collect": collect}[cmd](int(sys.argv[2]))
