"""Time zones, derived fields (next deadline, last/next edition), diffs and the review queue."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

KIND_LABELS = {
    "abstract": "Abstract",
    "paper": "Full paper",
    "arr": "ARR submission",
    "commitment": "ARR commitment",
    "rebuttal": "Author response",
    "notification": "Notification",
    "camera": "Camera-ready",
    "other": "Other",
}
SUBMISSION_KINDS = {"abstract", "paper", "arr", "commitment"}

AOE = timezone(timedelta(hours=-12), "AoE")
_ALIASES: dict[str, object] = {
    "AOE": AOE, "UTC": timezone.utc, "GMT": timezone.utc, "Z": timezone.utc,
    "PT": "America/Los_Angeles", "PST": "America/Los_Angeles", "PDT": "America/Los_Angeles",
    "MT": "America/Denver", "CT": "America/Chicago", "CST": "America/Chicago", "CDT": "America/Chicago",
    "ET": "America/New_York", "EST": "America/New_York", "EDT": "America/New_York",
    "CET": "Europe/Paris", "CEST": "Europe/Paris", "BST": "Europe/London", "EET": "Europe/Athens",
    "JST": "Asia/Tokyo", "KST": "Asia/Seoul", "SGT": "Asia/Singapore", "HKT": "Asia/Hong_Kong",
    "IST": "Asia/Kolkata", "AEST": "Australia/Sydney", "AEDT": "Australia/Sydney",
}
_OFFSET = re.compile(r"^(?:UTC|GMT)\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?$")


def resolve_tz(name: str | None):
    key = (name or "AoE").strip()
    hit = _ALIASES.get(key.upper())
    if isinstance(hit, str):
        return ZoneInfo(hit)
    if hit is not None:
        return hit
    m = _OFFSET.match(key.upper())
    if m:
        sign = -1 if m[1] == "-" else 1
        return timezone(sign * timedelta(hours=int(m[2]), minutes=int(m[3] or 0)))
    try:
        return ZoneInfo(key)
    except (ZoneInfoNotFoundError, ValueError):
        return AOE


def due_utc(d: dict) -> datetime:
    day = d["date"] if isinstance(d["date"], date) else date.fromisoformat(d["date"])
    hh, mm = (d.get("time") or "23:59").split(":")
    local = datetime(day.year, day.month, day.day, int(hh), int(mm), tzinfo=resolve_tz(d.get("tz")))
    return local.astimezone(timezone.utc)


def label_of(d: dict) -> str:
    """'Full paper', or 'Full paper · Cycle 2' when a qualifier label is set; 'other'/'rebuttal' use the label alone."""
    base, label = KIND_LABELS.get(d["kind"], d["kind"]), (d.get("label") or "").strip()
    if not label:
        return base
    return label if d["kind"] in ("other", "rebuttal") else f"{base} · {label}"


def is_submission(d: dict) -> bool:
    """Main submission deadlines only; kind=other (e.g. a demo-track deadline) is shown but never counts as 'next deadline'."""
    return d["kind"] in SUBMISSION_KINDS


def date_key(d: dict) -> tuple[str, str]:
    return d["kind"], (d.get("label") or "").strip().lower()


def iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------- enrichment

def _edition_brief(e: dict | None) -> dict | None:
    if not e:
        return None
    return {k: e.get(k) for k in ("year", "start", "end", "location", "status", "url")}


def derive_turnaround(venue: dict, editions: list[dict], next_deadline: dict | None) -> dict | None:
    """Estimate review duration (submission -> notification) from edition dates or explicit venue metadata."""
    # 1. Prefer the upcoming edition that carries next_deadline, else latest edition with both dates
    ordered = sorted(editions, key=lambda x: x["year"], reverse=True)
    if next_deadline:
        ordered.sort(key=lambda x: 0 if x["year"] == next_deadline.get("year") else 1)
    for e in ordered:
        dates = e.get("dates") or []
        subs = [d for d in dates if d["kind"] in ("paper", "arr")]
        notifs = [d for d in dates if d["kind"] == "notification"]
        if not subs or not notifs:
            continue
        # Match earliest main submission with earliest notification at least 10 days after it
        best = None
        for s in subs:
            sd = date.fromisoformat(s["date"])
            for n in notifs:
                nd = date.fromisoformat(n["date"])
                span = (nd - sd).days
                if 10 <= span <= 400 and (best is None or span < best[0]):
                    st = "confirmed" if s.get("status") == "confirmed" and n.get("status") == "confirmed" else "estimated"
                    best = (span, sd.isoformat(), nd.isoformat(), st, e["year"])
        if best:
            span, sd_iso, nd_iso, st, yr = best
            return {"days": span, "status": st, "source": "edition", "year": yr,
                    "submission_date": sd_iso, "notification_date": nd_iso, "note": None}

    t = venue.get("turnaround")
    if isinstance(t, dict) and isinstance(t.get("days"), int) and t["days"] > 0:
        return {"days": t["days"], "status": "confirmed" if t.get("source") else "estimated",
                "source": "venue", "year": None, "submission_date": None, "notification_date": None,
                "note": t.get("note")}
    return None


def enrich(venue: dict, editions: list[dict], now: datetime) -> dict:
    """Venue + its editions, with derived fields the UI, the calendar and agents all use."""
    today = now.date().isoformat()
    out, next_deadline, last_event, next_event = [], None, None, None
    for e in sorted(editions, key=lambda x: x["year"]):
        dates = []
        for d in sorted(e.get("dates", []), key=lambda x: (x["date"], x.get("time") or "23:59")):
            due = due_utc(d)
            dd = {**d, "label": label_of(d), "submission": is_submission(d), "due_utc": iso_z(due)}
            if dd["submission"] and due >= now and (next_deadline is None or dd["due_utc"] < next_deadline["due_utc"]):
                next_deadline = {**dd, "year": e["year"]}
            dates.append(dd)
        e = {**e, "dates": dates}
        out.append(e)
        finish = e.get("end") or e.get("start")
        if finish and finish < today:
            last_event = e
        elif e.get("start") and next_event is None:
            next_event = e
    return {
        **venue,
        "editions": out,
        "last_event": _edition_brief(last_event),
        "next_event": _edition_brief(next_event),
        "next_deadline": next_deadline,
        "turnaround_resolved": derive_turnaround(venue, out, next_deadline),
    }


# ---------------------------------------------------------------- diffs for the change log

def _fmt(v) -> str:
    if v is None or v == "":
        return "∅"
    s = str(v)
    return s if len(s) <= 60 else s[:57] + "…"


def _fmt_date(d: dict) -> str:
    t = f" {d['time']}" if d.get("time") else ""
    tz = f" {d.get('tz')}" if d.get("time") else ""
    est = " (est.)" if d.get("status") == "estimated" else ""
    return f"{d['date']}{t}{tz}{est}"


def diff_edition(old: dict | None, new: dict | None) -> list[str]:
    if old is None:
        return ["created"]
    if new is None:
        return ["deleted"]
    lines = []
    for f in ("start", "end", "location", "status", "url", "notes"):
        if old.get(f) != new.get(f):
            lines.append(f"{f}: {_fmt(old.get(f))} → {_fmt(new.get(f))}")
    od = {date_key(d): d for d in old.get("dates", [])}
    nd = {date_key(d): d for d in new.get("dates", [])}
    for k, d in nd.items():
        if k not in od:
            lines.append(f"+ {label_of(d)}: {_fmt_date(d)}")
        elif _fmt_date(od[k]) != _fmt_date(d):
            lines.append(f"{label_of(d)}: {_fmt_date(od[k])} → {_fmt_date(d)}")
    for k, d in od.items():
        if k not in nd:
            lines.append(f"− {label_of(d)} removed")
    return lines


def diff_fields(old: dict, new: dict) -> list[str]:
    lines = []
    for k in sorted(set(old) | set(new)):
        a, b = old.get(k), new.get(k)
        if a == b:
            continue
        if isinstance(a, (list, dict)) or isinstance(b, (list, dict)) or len(str(a or "")) > 60 or len(str(b or "")) > 60:
            lines.append(f"{k} updated")
        else:
            lines.append(f"{k}: {_fmt(a)} → {_fmt(b)}")
    return lines


# ---------------------------------------------------------------- projecting the next cycle

def _shift(iso_date: str, years: int) -> str:
    """Same weekday, as close as possible to the same calendar date `years` later (e.g. 2nd Thursday stays a Thursday)."""
    d = date.fromisoformat(iso_date)
    try:
        target = d.replace(year=d.year + years)
    except ValueError:  # 29 Feb
        target = d.replace(year=d.year + years, day=28)
    return (d + timedelta(weeks=round((target - d).days / 7))).isoformat()


_YEARS = {1: "one year", 2: "two years", 3: "three years"}


def project_edition(e: dict, years: int = 1) -> dict:
    """Estimate edition ``year + years`` from a stored edition (dates shifted, everything marked estimated).

    Parameters
    ----------
    e : dict
        The stored edition to project from (``year``, optional ``start``/``end``, ``dates``).
    years : int, optional
        How many years ahead to project (default 1).

    Returns
    -------
    dict
        The projected edition. Its ``notes`` name the source edition and the number of years shifted.
    """
    def clean(label):
        label = re.sub(r"\s*\([^)]*\)", "", label or "").strip()  # drop "(ends Apr 2)", "(Jul 2025)"
        return label or None
    return {
        "year": e["year"] + years,
        "location": None,
        "start": _shift(e["start"], years) if e.get("start") else None,
        "end": _shift(e["end"], years) if e.get("end") else None,
        "status": "estimated",
        "url": None,
        "source": None,
        "notes": f"Projected automatically from the {e['year']} edition (same weekday, "
                 f"{_YEARS.get(years, f'{years} years')} later). Replaced once announced.",
        "dates": [{"kind": d["kind"], "label": clean(d.get("label")), "date": _shift(d["date"], years),
                   "time": d.get("time"), "tz": d.get("tz") or "AoE", "status": "estimated"} for d in e.get("dates", [])],
    }


def projection_source(editions: list[dict]) -> dict | None:
    """The edition a projection starts from.

    Parameters
    ----------
    editions : list of dict
        The stored editions of one venue.

    Returns
    -------
    dict or None
        The most recent edition that has at least one submission date, or None if there is none.
    """
    return max((e for e in editions if any(is_submission(d) for d in e.get("dates", []))),
               key=lambda e: e["year"], default=None)


def projection_needed(venue: dict, editions: list[dict], now: datetime) -> dict | None:
    """If a dated venue has no upcoming submission deadline, return the projected next edition (else None).

    The projection starts from `projection_source` and is usually one year ahead; when the data is stale it
    goes up to three years ahead, to the first year that is not stored yet and has an upcoming deadline.
    """
    if venue["kind"] == "journal" or venue.get("auto_roll") is False or not editions:
        return None
    if enrich(venue, editions, now)["next_deadline"]:
        return None
    known = {e["year"] for e in editions}
    src = projection_source(editions)
    if not src:
        return None
    for step in range(1, 4):  # usually 1; more only if the data is several years stale
        cand = project_edition(src, step)
        if cand["year"] in known:
            continue
        if any(is_submission(d) and due_utc(d) >= now for d in cand["dates"]):
            return cand
    return None


# ---------------------------------------------------------------- review queue (for the agent)

# A daily job starts at about the same time every day and takes a while, so an edition it checked yesterday a little
# after the start would otherwise only be due tomorrow. "Not checked within N days" therefore allows this much.
DUE_SLACK = timedelta(hours=3)


def review_queue(venues: list[dict], now: datetime, estimated_days: int = 7, confirmed_days: int = 30,
                 horizon_days: int = 400, intervals: dict[str, int] | None = None) -> list[dict]:
    """What an agent should check now, most urgent first.

    Only upcoming editions are considered. An edition is due when it still has estimated information and
    wasn't checked in `estimated_days`, or is fully confirmed but wasn't checked in `confirmed_days`
    (deadline extensions happen). Editions whose next date is beyond `horizon_days` wait until they get closer.
    Venues without any upcoming deadline (and no automatic projection) are always listed.

    With `intervals` (venue id -> days; the venues users follow, each with the shortest update interval among its
    followers) only those venues are considered, and an edition is due when it wasn't checked within its venue's
    interval (less DUE_SLACK), estimated or confirmed alike.
    """
    today, now_z = now.date().isoformat(), iso_z(now)
    horizon = (now.date() + timedelta(days=horizon_days)).isoformat()
    items = []
    for v in venues:
        if v["kind"] == "journal" or (intervals is not None and v["id"] not in intervals):
            continue
        if not v.get("next_deadline"):
            items.append({"venue": v["id"], "year": None, "soonest": None, "checked_at": None, "issues": [
                "no upcoming submission deadline on record: find the next edition and PUT it (estimate from past years if not announced)"]})
        for e in v["editions"]:
            if (e.get("end") or e.get("start") or f"{e['year']}-12-31") < today:
                continue
            future = [d["date"] for d in e["dates"] if d["due_utc"] >= now_z] + ([e["start"]] if e.get("start") and e["start"] >= today else [])
            soonest = min(future) if future else None
            if soonest and soonest > horizon:
                continue
            issues = []
            if e.get("status") == "estimated":
                issues.append("event dates/location estimated" if e.get("start") else "event dates unknown")
            issues += [f"{d['label']} {d['date']} estimated" for d in e["dates"] if d["status"] == "estimated" and d["due_utc"] >= now_z]
            checked = e.get("checked_at")
            if intervals is not None:
                limit = iso_z(now - timedelta(days=intervals[v["id"]]) + DUE_SLACK)
            else:
                limit = iso_z(now - timedelta(days=estimated_days if issues else confirmed_days))
            if checked and checked >= limit:
                continue
            if not issues:
                issues.append("all confirmed; periodic re-check for extensions/changes")
            items.append({"venue": v["id"], "year": e["year"], "soonest": soonest, "checked_at": checked,
                          "issues": issues, "url": e.get("url"), "source": e.get("source")})
    items.sort(key=lambda x: (x["soonest"] is None and x["year"] is not None, x["soonest"] or "", x["venue"]))
    return items
