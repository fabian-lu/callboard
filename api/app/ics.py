"""iCalendar export (RFC 5545). Works as a download and as a subscribable feed."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

PRODID = "-//venues//Venue tracker//EN"


_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _esc(s: str) -> str:
    """Escape a string for an iCalendar TEXT value (RFC 5545, section 3.3.11).

    Line breaks of any style (``\\r\\n``, ``\\r``, ``\\n``) become the escaped ``\\n``; other control
    characters except tab are dropped, since TEXT may not contain them and a bare CR would end the
    content line early in many clients.

    Parameters
    ----------
    s : str
        Free text (a name, notes, a label).

    Returns
    -------
    str
        The escaped value, free of control characters other than tab.
    """
    s = _CONTROL.sub("", s.replace("\r\n", "\n").replace("\r", "\n"))
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _uri(s: str) -> str:
    """Clean a string for an iCalendar URI value (the ``URL`` property).

    Parameters
    ----------
    s : str
        The URL as stored.

    Returns
    -------
    str
        `s` without whitespace and control characters: they cannot be part of a URI, and a line
        break would otherwise end the content line or start a new property.
    """
    return re.sub(r"[\x00-\x20\x7f]", "", s)


def _fold(line: str) -> str:
    out, cur, limit = [], "", 75
    for ch in line:
        if len((cur + ch).encode()) > limit:
            out.append(cur)
            cur, limit = ch, 74
        else:
            cur += ch
    out.append(cur)
    return "\r\n ".join(out)


def _utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def build(venues: list[dict], what: set[str], include_estimated: bool, alarms: list[int], name: str, host: str) -> str:
    now = datetime.now(timezone.utc)
    stamp = _utc(now)
    cutoff = (now.date() - timedelta(days=400)).isoformat()
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
         f"X-WR-CALNAME:{_esc(name)}", "X-WR-CALDESC:Conference dates and submission deadlines",
         "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H"]

    def event(uid, props, alarm_days=()):
        L.extend(["BEGIN:VEVENT", f"UID:{uid}@{host}", f"DTSTAMP:{stamp}", *props])
        for n in alarm_days:
            L.extend(["BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER:-P{n}D", "DESCRIPTION:Deadline reminder", "END:VALARM"])
        L.append("END:VEVENT")

    for v in venues:
        for e in v["editions"]:
            if (e.get("end") or e.get("start") or f"{e['year']}-12-31") < cutoff:
                continue
            title = f"{v['short']} {e['year']}"
            if "events" in what and e.get("start") and (include_estimated or e["status"] != "estimated"):
                est = e["status"] == "estimated"
                end = date.fromisoformat(e.get("end") or e["start"]) + timedelta(days=1)
                desc = [v["name"]]
                if est:
                    desc.append("Dates estimated from previous years; this feed updates when they are announced.")
                if e.get("notes"):
                    desc.append(e["notes"])
                if e.get("url"):
                    desc.append(e["url"])
                props = [f"DTSTART;VALUE=DATE:{e['start'].replace('-', '')}", f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}",
                         f"SUMMARY:{_esc(title + (' · ' + e['location'] if e.get('location') else '') + (' (estimated)' if est else ''))}",
                         f"DESCRIPTION:{_esc(chr(10).join(desc))}", "TRANSP:TRANSPARENT"]
                if e.get("location"):
                    props.append(f"LOCATION:{_esc(e['location'])}")
                if e.get("url"):
                    props.append(f"URL:{_uri(e['url'])}")
                event(f"{v['id']}-{e['year']}-event", props)

            for d in e["dates"]:
                est = d["status"] == "estimated"
                if est and not include_estimated:
                    continue
                uid = f"{v['id']}-{e['year']}-{d['kind']}-{_slug(d.get('label') or '')}"
                desc = f"{title}: {d['label']}\n{d['date']} {d.get('time') or '23:59'} {d.get('tz') or 'AoE'}"
                if est:
                    desc += "\nEstimated from previous years; this feed updates when the date is announced."
                if e.get("url"):
                    desc += f"\n{e['url']}"
                if d["submission"]:
                    if "deadlines" not in what:
                        continue
                    due = datetime.fromisoformat(d["due_utc"].replace("Z", "+00:00"))
                    summary = f"Deadline: {title} {d['label']}" + (" (est.)" if est else "")
                    event(uid, [f"DTSTART:{_utc(due - timedelta(minutes=30))}", f"DTEND:{_utc(due)}",
                                f"SUMMARY:{_esc(summary)}",
                                f"DESCRIPTION:{_esc(desc)}"] + ([f"URL:{_uri(e['url'])}"] if e.get("url") else []),
                          alarm_days=alarms)
                else:
                    if "milestones" not in what:
                        continue
                    day = date.fromisoformat(d["date"])
                    event(uid, [f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
                                f"DTEND;VALUE=DATE:{(day + timedelta(days=1)).strftime('%Y%m%d')}",
                                f"SUMMARY:{_esc(f'{title}: ' + d['label'] + (' (est.)' if est else ''))}",
                                f"DESCRIPTION:{_esc(desc)}", "TRANSP:TRANSPARENT"])
    L.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in L) + "\r\n"
