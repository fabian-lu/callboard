"""Things the assistant does for a user: recommendations, proposing venues, asking for a date check."""
from __future__ import annotations

import logging
import re
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from . import backlog, recommend as rec
from . import tasks
from .auth import require_user
from .catalog import Matcher, enriched, need_venue
from .db import store
from .external import SHAPE_ERRORS, UpstreamError, UpstreamNotFound, malformed, openalex, short_id
from .models import HermesDelegateIn, ProposeIn, RecommendIn, Venue
from .security import rate_limit

router = APIRouter(tags=["assistant"])
log = logging.getLogger("callboard.assist")
PROPOSALS_PER_DAY, CHECKS_PER_DAY = 20, 30
_STOP = {"of", "on", "the", "and", "for", "in", "to", "a", "an", "at", "with", "de", "la", "und", "fur", "fuer", "des"}
_AREAS = [
    ("nlp", r"language|linguistic|\bnlp\b|text|speech|translation|dialog"),
    ("dm", r"data mining|knowledge discovery|retrieval|\bweb\b|database|recommend|data engineering|\bkdd\b|\bsigir\b"),
    ("stats", r"statistic|probabil|bayes"),
    ("bench", r"benchmark|dataset"),
    ("ml", r"learning|neural|intelligen|\bai\b"),
]
_JOURNALISH = re.compile(r"journal|transactions|letters|review|magazine|annals", re.I)


# ---------------------------------------------------------------- recommend

@router.post("/api/recommend", summary="Suggest venues for a research topic (OpenAlex)")
async def recommend(body: RecommendIn, user: dict = Depends(require_user)):
    rate_limit(f"recommend:{user['id']}", 30, 3600, "You asked for many recommendations; please try again in an hour.")
    catalogue = await run_in_threadpool(enriched, None, user)
    try:
        return await rec.recommend(body.queries, body.kinds, body.since_year, body.open_access_only, body.limit,
                                   catalogue, persist_backlog=True, user=user)
    except SHAPE_ERRORS as e:
        raise malformed("OpenAlex", e)


# ---------------------------------------------------------------- propose

def derive_short(name: str) -> str:
    m = re.search(r"\(([A-Za-z][A-Za-z0-9&-]{1,15})\)", name)
    if m:
        return m.group(1)
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", plain)
    if len(name) <= 16 or len(words) <= 1:
        return name.strip()
    sig = [w for w in words if w.lower() not in _STOP and not re.fullmatch(r"(19|20)\d\d", w)]
    return "".join(w[0].upper() for w in sig)[:10] or name[:16].strip()


def slugify(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40].strip("-") or "venue"


def guess_areas(text: str) -> list[str]:
    hits = [a for a, rx in _AREAS if re.search(rx, text, re.I)]
    return hits or ["ml"]


def _existing(catalogue: list[dict], openalex_id: str | None, names: list[str | None]) -> str | None:
    return Matcher(catalogue).match(openalex_id, names)


async def _already_listed(vid: str, user: dict) -> dict:
    """Answer a proposal for a venue that is already in the catalogue.

    Parameters
    ----------
    vid : str
        The id of the existing venue.
    user : dict
        The proposing user.

    Returns
    -------
    dict
        ``{"venue": <enriched venue>, "created": False}``. A ``backlog`` venue is first promoted to
        ``proposed`` with a ``research_venue`` task, as when it is followed: proposing it asks for
        exactly that research.
    """
    await run_in_threadpool(backlog.promote_on_follow, vid, user["id"])
    return {"venue": (await run_in_threadpool(enriched, vid, user))[0], "created": False}


@router.post("/api/venues/propose", summary="Add a venue to the catalogue as 'proposed' (or return the existing one)")
async def propose(body: ProposeIn, response: Response, user: dict = Depends(require_user)):
    catalogue = await run_in_threadpool(store.venues)
    found = _existing(catalogue, body.openalex_id, [body.name])
    if found:
        return await _already_listed(found, user)
    if await run_in_threadpool(tasks.count_recent, user["id"], "research_venue") >= PROPOSALS_PER_DAY:
        raise HTTPException(429, f"You can propose at most {PROPOSALS_PER_DAY} venues per day.")

    meta, oa_id = {}, body.openalex_id
    if oa_id:
        try:
            meta = await openalex(f"/sources/{oa_id}")
            oa_id = short_id(meta.get("id")) or oa_id
            if not isinstance(meta.get("summary_stats") or {}, dict) or not isinstance(meta.get("display_name") or "", str):
                meta = {}
        except UpstreamNotFound:
            raise HTTPException(400, f"OpenAlex has no source with id {oa_id}.")
        except UpstreamError as e:  # still accept the proposal; the maintainer fills in the details
            log.warning("proposal without OpenAlex metadata (%s)", e.message)
        found = _existing(catalogue, oa_id, [meta.get("display_name")])
        if found:  # OpenAlex merged the source into one we list under its canonical id or name
            return await _already_listed(found, user)

    display = meta.get("display_name")
    name = " ".join((display if display and display != display.lower() else body.name).split())
    short = derive_short(name)
    kind = body.kind or {"journal": "journal", "conference": "conference"}.get(meta.get("type")) or \
        ("journal" if _JOURNALISH.search(name) else "conference")
    h_index = (meta.get("summary_stats") or {}).get("h_index")
    venue = {
        "short": short, "name": name, "kind": kind, "areas": guess_areas(f"{name} {body.note or ''}"),
        "tier": "unranked",
        "summary": "Proposed by a Callboard user; not reviewed yet.",
        "scope": "Not researched yet.",
        "submission": "Not researched yet.",
        "url": body.url or meta.get("homepage_url") or "",
        "publisher": meta.get("host_organization_name"),
        "open_access": meta.get("is_oa") if meta else None,
        "notes": f"OpenAlex h-index: {h_index} (all-time, not h5)." if h_index is not None else None,
        "openalex_id": oa_id, "issn": [i for i in (meta.get("issn") or []) if isinstance(i, str)],
        "review_status": "proposed", "added_by": user["id"],
    }

    def create() -> str:
        base = slugify(short)
        for n in range(1, 100):
            vid = base if n == 1 else f"{base}-{n}"
            if store.venue(vid):
                continue
            data = Venue.model_validate({**venue, "id": vid}).model_dump(mode="json")
            try:
                store.insert_venue(data, "proposal", ["proposed by a user; waiting for research"], "proposed venue")
            except IntegrityError:
                continue
            tasks.create("research_venue", vid, {"name": name, "url": venue["url"] or None, "openalex_id": oa_id,
                                                 "note": body.note}, user["id"])
            return vid
        raise HTTPException(409, "Could not find a free id for this venue.")

    vid = await run_in_threadpool(create)
    response.status_code = 201
    return {"venue": (await run_in_threadpool(enriched, vid, user))[0], "created": True}


@router.post("/api/venues/{vid}/request-check", summary="Ask the maintainer to re-check this venue's dates")
def request_check(vid: str, user: dict = Depends(require_user)):
    v = need_venue(vid)
    t = tasks.open_task("check_dates", vid)
    if t:
        return {"task_id": t["id"]}
    if tasks.count_recent(user["id"], "check_dates") >= CHECKS_PER_DAY:
        raise HTTPException(429, f"You can request at most {CHECKS_PER_DAY} checks per day.")
    t = tasks.create("check_dates", vid, {"name": v["name"], "url": v.get("url"), "openalex_id": v.get("openalex_id"),
                                          "note": None}, user["id"])
    return {"task_id": t["id"]}


@router.post("/api/hermes/delegate", summary="Hand off an open scholarly web-research question to the Hermes agent")
def delegate_to_hermes(body: HermesDelegateIn, user: dict = Depends(require_user)):
    rate_limit(f"hermes:{user['id']}", 25, 3600, "Too many background research tasks; please wait a little.")
    vid = body.venue_id.strip() if body.venue_id else None
    v = store.venue(vid) if vid else None
    if vid and not v:
        vid = None
    name = (body.name or (v or {}).get("name") or None)
    url = (body.url or (v or {}).get("url") or None)
    oa_id = (v or {}).get("openalex_id")
    t = tasks.create("web_research", vid, {
        "name": name,
        "url": url,
        "openalex_id": oa_id,
        "note": body.question,
    }, user["id"])
    return t
