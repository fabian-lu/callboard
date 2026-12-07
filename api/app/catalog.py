"""Catalogue helpers shared by the routers: enriched venues (+ the caller's board state), matching, roll-forward."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select

from . import core, db
from .db import store


def now() -> datetime:
    return datetime.now(timezone.utc)


def board_map(user_id: str) -> dict[str, dict]:
    with db.engine.connect() as c:
        rows = c.execute(select(db.board_items).where(db.board_items.c.user_id == user_id)).all()
    return {r.venue_id: {"status": r.status, "priority": r.priority, "note": r.note} for r in rows}


def followed_intervals() -> dict[str, int]:
    """Venue id -> update interval in days, for the venues at least one user follows: the shortest interval
    (users.check_days) among its followers. Only venue ids and intervals leave this function, never who follows."""
    q = (select(db.board_items.c.venue_id, func.min(db.users.c.check_days))
         .join(db.users, db.users.c.id == db.board_items.c.user_id)
         .where(db.board_items.c.status == "following").group_by(db.board_items.c.venue_id))
    with db.engine.connect() as c:
        return {vid: days for vid, days in c.execute(q)}


def enriched(vid: str | None = None, user: dict | None = None) -> list[dict]:
    """v1 enrichment; with a user, each venue also gets `my` (board state or null)."""
    t = now()
    eds: dict[str, list] = {}
    for e in store.editions(vid):
        eds.setdefault(e.pop("venue"), []).append(e)
    venues = [store.venue(vid)] if vid else store.venues()
    out = [core.enrich(v, eds.get(v["id"], []), t) for v in venues if v]
    if user:
        mine = board_map(user["id"])
        for v in out:
            v["my"] = mine.get(v["id"])
    return out


def need_venue(vid: str) -> dict:
    v = store.venue(vid)
    if not v:
        raise HTTPException(404, f"Unknown venue '{vid}'")
    return v


# ---------------------------------------------------------------- matching (recommend, propose, profile)

_STRIP = re.compile(r"^(the |proceedings of (the )?)+")
_ACL = re.compile(r"\bassociation for computational linguistics\b")
_FILLER = re.compile(r"\b(international|annual)\b")
_ACRONYM = re.compile(r"\(([A-Za-z][A-Za-z0-9&+-]{1,15})\)")


def norm(s: str | None) -> str:
    """Lower-case; accents, punctuation, parentheses, years, ordinals and the words 'international'/'annual'
    removed; '&' = 'and', 'Association for Computational Linguistics' = 'ACL'; no leading 'the'/'proceedings of'."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("&", " and ")
    s = re.sub(r"\([^)]*\)", " ", s)  # "(Volume 1: Long Papers)", "(NeurIPS)"
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\b((19|20)\d\d|\d+(st|nd|rd|th))\b", " ", s)  # years, "63rd"
    s = _FILLER.sub(" ", _ACL.sub("acl", s))
    s = " ".join(s.split())
    return _STRIP.sub("", s).strip()


def acronyms(s: str | None) -> list[str]:
    """'Conference … (NAACL-HLT)' -> ['NAACL-HLT', 'NAACL']."""
    out = []
    for a in _ACRONYM.findall(s or ""):
        out += [a] + ([a.split("-")[0]] if "-" in a else [])
    return out


class Matcher:
    """Catalogue lookup by OpenAlex source id, then normalised name/short, then an acronym in parentheses."""

    def __init__(self, venues: list[dict]):
        self.by_oa, self.by_name, self.by_short, self.by_conf = {}, {}, {}, {}
        for v in venues:
            if v.get("kind") in ("conference", "track"):
                k = re.sub(r"^conference on ", "", norm(v.get("name")))
                if k:
                    self.by_conf.setdefault(k, v["id"])
            if v.get("openalex_id"):
                self.by_oa.setdefault(v["openalex_id"], v["id"])
            for key in (v.get("short"), v.get("name")):
                k = norm(key)
                if k:
                    self.by_name.setdefault(k, v["id"])
            if norm(v.get("short")):
                self.by_short.setdefault(norm(v["short"]), v["id"])

    def match(self, openalex_id: str | None = None, names: list[str | None] = (), conference: bool = False) -> str | None:
        """`conference=True` (OpenAlex says it is one) also ignores a leading 'Conference on' (NeurIPS)."""
        if openalex_id and openalex_id in self.by_oa:
            return self.by_oa[openalex_id]
        for n in names:
            k = norm(n)
            if k and k in self.by_name:
                return self.by_name[k]
        for n in names:
            for a in acronyms(n):
                if norm(a) in self.by_short:
                    return self.by_short[norm(a)]
        if conference:
            for n in names:
                k = re.sub(r"^conference on ", "", norm(n))
                if k and k in self.by_conf:
                    return self.by_conf[k]
        return None


# ---------------------------------------------------------------- roll-forward (unchanged from v1)

def roll_forward() -> list[str]:
    """Give every dated venue an upcoming cycle: when the last known deadline has passed, project the next
    edition (same weekday, one year later, all estimated). The agent later replaces it with official dates.

    Returns
    -------
    list of str
        ``"<venue id>/<year>"`` of every projected edition. Each lands in the change log as
        ``projected from <source year>``.
    """
    t, made = now(), []
    for v in store.venues():
        eds = store.editions(v["id"])
        for e in eds:
            e.pop("venue", None)
        new = core.projection_needed(v, eds, t)
        if new:
            src_year = core.projection_source(eds)["year"]  # may be 2-3 years back when the data is stale
            store.save_edition(v["id"], new, "auto", "projected", [f"projected from {src_year}"] +
                               [f"+ {core.label_of(d)}: ≈ {d['date']}" for d in new["dates"] if core.is_submission(d)],
                               reason="no upcoming deadline on record", checked=False)
            made.append(f"{v['id']}/{new['year']}")
    return made
