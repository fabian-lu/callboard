"""E1: backtest of the projection rule.

For a conference with editions in years Y-1 and Y, the production projection (api/app/core.py, project_edition)
is given only edition Y-1 and its estimate is compared with the actual dates of edition Y.

Two data sets:
  catalogue  the seed catalogue (api/seed/editions.yaml): actual = dates marked confirmed in year Y.
  ccfddl     the open ccf-deadlines data (github.com/ccfddl/ccf-deadlines, MIT licence), pinned to one commit:
             editions with a single submission round (one abstract and/or paper deadline); editions with several
             rounds or cycles are excluded because their rounds cannot be matched one to one.

Conditions:
  callboard  same weekday, nearest to the same calendar date (production rule)
  same_date  same calendar date one year later (baseline)
  offset     the Y-1 offset between date and conference start, applied to the actual start of Y (reference; it
             uses information the rule does not have)

Usage:  .venv/bin/python projection_backtest.py
Output: results/e1_projection_backtest.json and results/e1_projection_backtest.md
"""
from __future__ import annotations

import re
import tarfile
import urllib.request
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
import yaml

from common import CACHE, SEED, bootstrap, save, stamp, RESULTS

from app import core  # production code

CCF_COMMIT = "509e9261bcae9a2090927a271a32e102a712f16d"  # ccfddl/ccf-deadlines main, 2026-12-01
CCF_DIR = CACHE / "ccf-deadlines"
FIRST_TARGET_YEAR = 2023  # ccfddl pairs (2022, 2023) onwards; earlier years were irregular (pandemic)
SUBMISSION = core.SUBMISSION_KINDS
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


# ---------------------------------------------------------------- conditions

def clean_label(label: str | None) -> str:
    return re.sub(r"\s*\([^)]*\)", "", label or "").strip().lower()


def key(d: dict) -> tuple[str, str]:
    return d["kind"], clean_label(d.get("label"))


def same_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    try:
        return d.replace(year=d.year + 1).isoformat()
    except ValueError:
        return d.replace(year=d.year + 1, day=28).isoformat()


def project(src: dict, tgt: dict) -> list[dict]:
    """One row per actual date of the target edition (and its start), with the estimate of each condition."""
    proj = core.project_edition(src, 1)
    p_by_key = {key(d): d["date"] for d in proj["dates"]}
    s_by_key = {key(d): d["date"] for d in src.get("dates", [])}
    rows = []
    actual = [d for d in tgt.get("dates", []) if d.get("status", "confirmed") == "confirmed"]
    for d in actual:
        k = key(d)
        row = {"kind": d["kind"], "label": k[1], "group": "submission" if d["kind"] in SUBMISSION else "other",
               "actual": str(d["date"])}
        if k in p_by_key:
            row["callboard"] = p_by_key[k]
            row["same_date"] = same_date(s_by_key[k])
            if src.get("start") and tgt.get("start") and tgt.get("start_confirmed", True):
                off = date.fromisoformat(s_by_key[k]) - date.fromisoformat(str(src["start"]))
                row["offset"] = (date.fromisoformat(str(tgt["start"])) + off).isoformat()
        rows.append(row)
    if src.get("start") and tgt.get("start") and tgt.get("start_confirmed", True):
        rows.append({"kind": "start", "label": "", "group": "start", "actual": str(tgt["start"]),
                     "callboard": proj["start"], "same_date": same_date(str(src["start"]))})
    # projected dates without an actual counterpart (e.g. a dropped abstract deadline)
    a_keys = {key(d) for d in actual}
    extra = [k for k in p_by_key if k not in a_keys]
    return rows, extra


# ---------------------------------------------------------------- data: seed catalogue

def iso(v) -> str | None:
    return v.isoformat() if isinstance(v, date) else (str(v) if v else None)


def catalogue_pairs() -> tuple[list[dict], list[str]]:
    venues = {v["id"]: v for v in yaml.safe_load((SEED / "venues.yaml").read_text())}
    editions = yaml.safe_load((SEED / "editions.yaml").read_text())
    by_venue = defaultdict(dict)
    for e in editions:
        e = dict(e)
        e["start"], e["end"] = iso(e.get("start")), iso(e.get("end"))
        e["dates"] = [{**d, "date": iso(d["date"])} for d in e.get("dates", [])]
        # the edition's start is only used as truth when the edition itself is marked confirmed
        e["start_confirmed"] = e.get("status") == "confirmed"
        by_venue[e["venue"]][e["year"]] = e
    pairs, excluded = [], []
    for vid, v in venues.items():
        if v["kind"] == "journal":
            continue
        if v.get("auto_roll") is False:
            excluded.append(vid)
            continue
        eds = by_venue[vid]
        for y in sorted(eds):
            src, tgt = eds.get(y - 1), eds[y]
            if not src or not any(d["kind"] in SUBMISSION for d in src["dates"]):
                continue
            if not any(d.get("status") == "confirmed" for d in tgt["dates"]):
                continue
            pairs.append({"venue": vid, "kind": v["kind"], "src": src, "tgt": tgt})
    return pairs, excluded


# ---------------------------------------------------------------- data: ccf-deadlines

def fetch_ccf() -> None:
    if (CCF_DIR / "conference").exists():
        return
    CCF_DIR.mkdir(parents=True, exist_ok=True)
    tgz = CACHE / "ccf.tar.gz"
    urllib.request.urlretrieve(f"https://codeload.github.com/ccfddl/ccf-deadlines/tar.gz/{CCF_COMMIT}", tgz)
    with tarfile.open(tgz) as t:
        members = [m for m in t.getmembers() if "/conference/" in m.name or m.name.endswith("/LICENSE")]
        for m in members:
            m.name = m.name.split("/", 1)[1]
        t.extractall(CCF_DIR, members=members, filter="data")


_RANGE = re.compile(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})\b.*?(\d{4})")


def parse_start(text: str | None, year: int) -> str | None:
    """'August 2-4, 2021' / 'Dec 10-16, 2023' / 'April 30 - May 3, 2024' -> first day."""
    if not text:
        return None
    m = _RANGE.search(text)
    if not m or m[1].lower()[:3] not in MONTHS:
        return None
    try:
        return date(int(m[3]), MONTHS[m[1].lower()[:3]], int(m[2])).isoformat()
    except ValueError:
        return None


def ccf_day(s) -> str | None:
    s = str(s or "").strip()
    return s[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", s) else None


def ccf_pairs() -> tuple[list[dict], dict]:
    fetch_ccf()
    stats = {"conferences": 0, "editions": 0, "multi_round_editions": 0, "no_deadline_editions": 0}
    pairs = []
    for f in sorted((CCF_DIR / "conference").rglob("*.yml")):
        if f.name == "types.yml":
            continue
        try:
            docs = yaml.safe_load(f.read_text()) or []
        except yaml.YAMLError:
            continue
        for conf in docs if isinstance(docs, list) else []:
            if not isinstance(conf, dict) or not conf.get("confs"):
                continue
            stats["conferences"] += 1
            eds = {}
            for c in conf["confs"]:
                if not isinstance(c, dict) or not isinstance(c.get("year"), int):
                    continue
                stats["editions"] += 1
                tl = [t for t in (c.get("timeline") or []) if isinstance(t, dict)]
                if len(tl) != 1:
                    stats["multi_round_editions" if len(tl) > 1 else "no_deadline_editions"] += 1
                    continue
                paper, abstract = ccf_day(tl[0].get("deadline")), ccf_day(tl[0].get("abstract_deadline"))
                if not paper:
                    stats["no_deadline_editions"] += 1
                    continue
                dates = [{"kind": "paper", "date": paper, "status": "confirmed"}]
                if abstract:
                    dates.append({"kind": "abstract", "date": abstract, "status": "confirmed"})
                eds[c["year"]] = {"year": c["year"], "start": parse_start(c.get("date"), c["year"]),
                                  "dates": dates, "start_confirmed": True}
            name = f"{f.parent.name}/{conf.get('title') or f.stem}"
            for y, tgt in eds.items():
                if y >= FIRST_TARGET_YEAR and (y - 1) in eds:
                    pairs.append({"venue": name, "kind": "conference", "src": eds[y - 1], "tgt": tgt,
                                  "area": f.parent.name})
    return pairs, stats


# ---------------------------------------------------------------- metrics

def rows_for(pairs: list[dict]) -> tuple[list[dict], int]:
    out, extra_n = [], 0
    for p in pairs:
        rows, extra = project(p["src"], p["tgt"])
        for r in rows:
            r["venue"], r["year"] = p["venue"], p["tgt"]["year"]
        out += rows
        extra_n += len(extra)
    return out, extra_n


def err(r: dict, cond: str) -> int | None:
    if not r.get(cond):
        return None
    return (date.fromisoformat(r[cond]) - date.fromisoformat(r["actual"])).days


def summary(rows: list[dict], cond: str) -> dict:
    e = [err(r, cond) for r in rows]
    e = [x for x in e if x is not None]
    if not e:
        return {"n": 0}
    a = np.abs(e)
    by_venue = defaultdict(list)
    for r in rows:
        x = err(r, cond)
        if x is not None:
            by_venue[r["venue"]].append(x)
    units = list(by_venue.values())

    def within7(us):
        xs = [abs(x) for u in us for x in u]
        return float(np.mean(np.array(xs) <= 7)) if xs else float("nan")

    def later(us):
        xs = [x for u in us for x in u]
        return float(np.mean(np.array(xs) > 0)) if xs else float("nan")

    def med(us):
        xs = [abs(x) for u in us for x in u]
        return float(np.median(xs)) if xs else float("nan")

    return {
        "n": len(e), "venues": len(units),
        "median_abs_days": float(np.median(a)), "median_abs_ci": bootstrap(units, med),
        "p90_abs_days": float(np.percentile(a, 90)),
        "mean_signed_days": float(np.mean(e)),
        "within_0": float(np.mean(a == 0)),
        "within_7": float(np.mean(a <= 7)), "within_7_ci": bootstrap(units, within7),
        "within_14": float(np.mean(a <= 14)),
        "later_than_actual": float(np.mean(np.array(e) > 0)), "later_ci": bootstrap(units, later),
        "later_by_more_than_7": float(np.mean(np.array(e) > 7)),
        "errors": sorted(e),
    }


def analyse(rows: list[dict], extra_n: int) -> dict:
    res = {}
    for group in ("submission", "other", "start"):
        g = [r for r in rows if r["group"] == group]
        res[group] = {
            "actual_dates": len(g),
            "with_projection": sum(1 for r in g if r.get("callboard")),
            **{c: summary(g, c) for c in ("callboard", "same_date", "offset")},
        }
    res["projected_without_actual"] = extra_n
    return res


def fmt_pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def table(title: str, res: dict) -> str:
    lines = [f"### {title}", "",
             "| Condition | n | median abs. error (days) [95% CI] | P90 | exact | within 7 d [95% CI] | within 14 d | later than actual [95% CI] | later by > 7 d |",
             "|---|---|---|---|---|---|---|---|---|"]
    names = {"same_date": "Same calendar date", "callboard": "Callboard rule (same weekday)",
             "offset": "Offset to conference start (reference)"}
    for c in ("same_date", "callboard", "offset"):
        s = res["submission"][c]
        if not s.get("n"):
            continue
        lines.append(
            f"| {names[c]} | {s['n']} | {s['median_abs_days']:.1f} [{s['median_abs_ci'][0]:.1f}, {s['median_abs_ci'][1]:.1f}] "
            f"| {s['p90_abs_days']:.0f} | {fmt_pct(s['within_0'])} | {fmt_pct(s['within_7'])} "
            f"[{fmt_pct(s['within_7_ci'][0])}, {fmt_pct(s['within_7_ci'][1])}] | {fmt_pct(s['within_14'])} "
            f"| {fmt_pct(s['later_than_actual'])} [{fmt_pct(s['later_ci'][0])}, {fmt_pct(s['later_ci'][1])}] "
            f"| {fmt_pct(s['later_by_more_than_7'])} |")
    sub = res["submission"]
    lines += ["", f"Submission dates: {sub['actual_dates']} actual, {sub['with_projection']} with a projected "
                  f"counterpart; {res['projected_without_actual']} projected dates had no actual counterpart."]
    for g in ("other", "start"):
        s = res[g]["callboard"]
        if s.get("n"):
            lines.append(f"{g.capitalize()}: n = {s['n']}, median abs. error {s['median_abs_days']:.1f} days, "
                         f"within 7 days {fmt_pct(s['within_7'])}, later than actual {fmt_pct(s['later_than_actual'])}.")
    return "\n".join(lines)


def shift_properties() -> dict:
    """Side check of core._shift over every day of 2000-2099: weekday kept, within 4 days of the same date."""
    worst, n = 0, 0
    d = date(2000, 1, 1)
    while d.year < 2100:
        for years in (1, 2, 3):
            s = date.fromisoformat(core._shift(d.isoformat(), years))
            assert s.weekday() == d.weekday(), d
            try:
                same = d.replace(year=d.year + years)
            except ValueError:
                same = d.replace(year=d.year + years, day=28)
            worst = max(worst, abs((s - same).days))
            n += 1
        d += timedelta(days=1)
    return {"checked": n, "weekday_kept": True, "max_days_from_same_date": worst}


def main() -> None:
    cat_pairs, excluded = catalogue_pairs()
    cat_rows, cat_extra = rows_for(cat_pairs)
    ccf, ccf_stats = ccf_pairs()
    ccf_rows, ccf_extra = rows_for(ccf)
    by_year = {}
    for y in sorted({r["year"] for r in ccf_rows}):
        rows = [r for r in ccf_rows if r["year"] == y and r["group"] == "submission"]
        by_year[y] = {c: {k: v for k, v in summary(rows, c).items() if k != "errors"} for c in ("callboard", "same_date")}
    result = {
        **stamp(),
        "ccf_commit": CCF_COMMIT,
        "shift_properties": shift_properties(),
        "catalogue": {"pairs": len(cat_pairs), "venues": len({p["venue"] for p in cat_pairs}),
                      "pair_list": [f"{p['venue']} {p['src']['year']}->{p['tgt']['year']}" for p in cat_pairs],
                      "excluded_auto_roll_false": excluded, "results": analyse(cat_rows, cat_extra),
                      "rows": cat_rows},
        "ccfddl": {"pairs": len(ccf), "venues": len({p["venue"] for p in ccf}),
                   "first_target_year": FIRST_TARGET_YEAR, "data": ccf_stats,
                   "results": analyse(ccf_rows, ccf_extra), "by_target_year": by_year},
    }
    save("e1_projection_backtest.json", result)
    md = ["# E1: projection backtest", "",
          f"Run {result['run_at']}, commit {result['commit']}, ccf-deadlines {CCF_COMMIT[:12]}.", "",
          f"`_shift` side check: {result['shift_properties']}", "",
          table(f"Catalogue: {len(cat_pairs)} venue-year pairs, {result['catalogue']['venues']} venues "
                f"(excluded, auto_roll false: {', '.join(excluded)})", result["catalogue"]["results"]), "",
          table(f"ccf-deadlines: {len(ccf)} venue-year pairs, {result['ccfddl']['venues']} conferences, "
                f"target years {FIRST_TARGET_YEAR}+ (single-round editions only; {ccf_stats})",
                result["ccfddl"]["results"]), ""]
    md += ["### ccf-deadlines by target year (submission dates)", "",
           "| Year | n | Callboard within 7 d | Callboard later | Same date within 7 d | Same date later |", "|---|---|---|---|---|---|"]
    for y, r in by_year.items():
        c, s = r["callboard"], r["same_date"]
        if c.get("n"):
            md.append(f"| {y} | {c['n']} | {fmt_pct(c['within_7'])} | {fmt_pct(c['later_than_actual'])} | "
                      f"{fmt_pct(s['within_7'])} | {fmt_pct(s['later_than_actual'])} |")
    (RESULTS / "e1_projection_backtest.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
