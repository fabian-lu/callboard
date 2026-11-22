"""Research profile per user: storage, PATCH merge, assistant notes, publication import (OpenAlex / Semantic Scholar)."""
from __future__ import annotations

import re
import secrets
from collections import Counter

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from . import db
from .catalog import Matcher, norm
from .db import store
from .external import UpstreamNotFound, openalex, s2, short_id
from .models import Profile

MAX_NOTES, MAX_PUBLICATIONS, TOP_N = 100, 500, 15
ORCID_RE = re.compile(r"(\d{4}-\d{4}-\d{4}-\d{3}[\dX])$")


def empty() -> dict:
    return Profile().model_dump(mode="json")


def load(uid: str) -> dict:
    with db.engine.connect() as c:
        r = c.execute(select(db.profiles.c.data).where(db.profiles.c.user_id == uid)).first()
    return {**empty(), **(r.data if r else {})}


def save(uid: str, data: dict) -> dict:
    now = db.utcnow()
    data = Profile.model_validate({**data, "updated_at": db.z(now)}).model_dump(mode="json")
    stmt = pg_insert(db.profiles).values(user_id=uid, data=data, updated_at=now)
    stmt = stmt.on_conflict_do_update(index_elements=[db.profiles.c.user_id],
                                      set_={"data": stmt.excluded.data, "updated_at": stmt.excluded.updated_at})
    with db.engine.begin() as c:
        c.execute(stmt)
    return data


def patch(uid: str, changes: dict) -> dict:
    p = load(uid)
    for k, v in changes.items():
        if k == "onboarded":
            if v and not p.get("onboarded_at"):
                p["onboarded_at"] = db.z(db.utcnow())
            elif v is False:
                p["onboarded_at"] = None
        elif k in ("preferences", "links") and v is not None:
            p[k] = {**p[k], **v}
        elif k in ("preferences", "links"):
            p[k] = empty()[k]
        elif k in ("fields", "keywords", "methods") and v is None:
            p[k] = []
        else:
            p[k] = v
    return save(uid, p)


def add_note(uid: str, text: str) -> dict:
    text = " ".join(text.split())
    if not text:
        raise HTTPException(400, "The note is empty.")
    p = load(uid)
    if len(p["assistant_notes"]) >= MAX_NOTES:
        raise HTTPException(400, f"A profile can hold at most {MAX_NOTES} notes; delete some first.")
    p["assistant_notes"].append({"id": secrets.token_hex(6), "text": text, "created_at": db.z(db.utcnow())})
    return save(uid, p)


def delete_note(uid: str, note_id: str) -> dict:
    p = load(uid)
    keep = [n for n in p["assistant_notes"] if n["id"] != note_id]
    if len(keep) == len(p["assistant_notes"]):
        raise HTTPException(404, "No such note.")
    p["assistant_notes"] = keep
    return save(uid, p)


# ---------------------------------------------------------------- import

def parse_orcid(raw: str) -> str:
    m = ORCID_RE.search(raw.strip().rstrip("/").upper())
    if not m:
        raise HTTPException(400, "That does not look like an ORCID iD (expected 0000-0000-0000-0000).")
    return m.group(1)


def parse_s2_id(raw: str) -> str:
    v = raw.strip().rstrip("/").rsplit("/", 1)[-1]
    if not v.isdigit() or len(v) > 20:
        raise HTTPException(400, "A Semantic Scholar author id is a number, e.g. 1741101.")
    return v


def _pub_key(title: str) -> str:
    return " ".join(title.lower().split())


def _pub(title, year, venue, venue_oa, url, source) -> dict:
    """Coerce upstream values so odd data never breaks profile validation."""
    return {"title": " ".join(str(title).split())[:500], "year": year if isinstance(year, int) else None,
            "venue": str(venue)[:300] if venue else None, "venue_openalex_id": str(venue_oa) if venue_oa else None,
            "url": str(url)[:500] if url else None, "source": source}


async def fetch_openalex(orcid: str) -> tuple[str, list[dict], Counter]:
    try:
        author = await openalex(f"/authors/https://orcid.org/{orcid}")
    except UpstreamNotFound:
        raise HTTPException(404, f"OpenAlex does not know an author with ORCID {orcid}.")
    aid = short_id(author.get("id"))
    if not aid:
        raise HTTPException(404, f"OpenAlex does not know an author with ORCID {orcid}.")
    works = await openalex("/works", {"filter": f"author.id:{aid}", "sort": "publication_date:desc", "per_page": 200,
                                      "select": "id,title,publication_year,primary_location,doi,topics,concepts"})
    pubs, topics = [], Counter()
    for w in works.get("results") or []:
        title = str(w.get("title") or "").strip()
        if not title:
            continue
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        pubs.append(_pub(title, w.get("publication_year"), src.get("display_name"), short_id(src.get("id")),
                         w.get("doi") or loc.get("landing_page_url") or w.get("id"), "openalex"))
        names = [str(t["display_name"]) for t in (w.get("topics") or []) if t.get("display_name")]
        if not names:
            names = [str(c["display_name"]) for c in (w.get("concepts") or [])
                     if c.get("display_name") and (c.get("level") or 0) >= 1 and (c.get("score") or 0) >= 0.3]
        topics.update(set(names))
    return aid, pubs, topics


async def fetch_s2(author_id: str) -> list[dict]:
    try:
        data = await s2(f"/author/{author_id}/papers", {"fields": "title,year,venue,externalIds,url", "limit": 100})
    except UpstreamNotFound:
        raise HTTPException(404, f"Semantic Scholar does not know an author with id {author_id}.")
    pubs = []
    for p in data.get("data") or []:
        title = str(p.get("title") or "").strip()
        if not title:
            continue
        doi = (p.get("externalIds") or {}).get("DOI")
        pubs.append(_pub(title, p.get("year"), p.get("venue"), None,
                         f"https://doi.org/{doi}" if doi else p.get("url"), "semantic_scholar"))
    return pubs


def merge_import(uid: str, pubs: list[dict], topics: Counter | None, links: dict) -> dict:
    p = load(uid)
    by_key = {_pub_key(x["title"]): x for x in p["publications"]}
    for x in pubs:
        k = _pub_key(x["title"])
        if k in by_key:
            old = by_key[k]
            for f in ("year", "venue", "venue_openalex_id", "url"):
                if not old.get(f) and x.get(f):
                    old[f] = x[f]
        else:
            by_key[k] = x
    merged = sorted(by_key.values(), key=lambda x: (-(x.get("year") or 0), x["title"].lower()))[:MAX_PUBLICATIONS]
    p["publications"] = merged
    if topics:
        p["derived"]["topics"] = [{"name": n, "count": c} for n, c in topics.most_common(TOP_N)]
    p["derived"]["venues"] = derive_venues(merged)
    p["links"] = {**p["links"], **{k: v for k, v in links.items() if v}}
    return save(uid, p)


def derive_venues(pubs: list[dict]) -> list[dict]:
    """Top venues by number of publications; the same venue with and without an OpenAlex id is counted once."""
    groups: dict[str, dict] = {}
    for x in pubs:
        key_id = x.get("venue_openalex_id")
        key_name = ("n:" + norm(x.get("venue"))) if norm(x.get("venue")) else None
        if not key_id and not key_name:
            continue
        g = (groups.get(key_id) if key_id else None) or (groups.get(key_name) if key_name else None)
        if g is None:
            g = {"name": x.get("venue") or key_id, "openalex_id": key_id, "count": 0}
        if key_id and not g["openalex_id"]:
            g["openalex_id"] = key_id
        for k in (key_id, key_name):
            if k:
                groups.setdefault(k, g)
        g["count"] += 1
    unique = list({id(g): g for g in groups.values()}.values())
    matcher = Matcher(store.venues())
    out = [{**g, "venue_id": matcher.match(g["openalex_id"], [g["name"]])} for g in unique]
    out.sort(key=lambda g: (-g["count"], g["name"].lower()))
    return out[:TOP_N]
