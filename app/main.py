"""Venues: an overview of publication venues with dates, an .ics feed, and a small write API for agents."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import core, ics, seed
from .db import Store
from .models import Edition, EditionPatch, EditionWrite, Venue, VenueCreate, VenuePatch, Verify

ROOT = Path(__file__).resolve().parent.parent
store = Store(os.environ.get("VENUES_DB", str(ROOT / "data" / "venues.db")))
if store.is_empty():
    seed.load(store)


def _tokens() -> dict[str, str]:
    """VENUES_API_TOKENS="hermes:<token>,fabian:<token>" -> {token: name}."""
    out = {}
    for part in os.environ.get("VENUES_API_TOKENS", "").split(","):
        if ":" in part:
            name, tok = part.split(":", 1)
            if tok.strip():
                out[tok.strip()] = name.strip()
    return out


TOKENS = _tokens()
log = logging.getLogger("venues")


def roll_forward() -> list[str]:
    """Give every dated venue an upcoming cycle: when the last known deadline has passed, project the next
    edition (same weekday, one year later, all estimated). The agent later replaces it with official dates."""
    now, made = _now(), []
    for v in store.venues():
        eds = store.editions(v["id"])
        for e in eds:
            e.pop("venue", None)
        new = core.projection_needed(v, eds, now)
        if new:
            src_year = new["year"] - 1
            store.save_edition(v["id"], new, "auto", "projected", [f"projected from {src_year}"] +
                               [f"+ {core.label_of(d)}: ≈ {d['date']}" for d in new["dates"] if core.is_submission(d)],
                               reason="no upcoming deadline on record", checked=False)
            made.append(f"{v['id']}/{new['year']}")
    return made


async def _roll_loop():
    while True:
        try:
            made = await asyncio.to_thread(roll_forward)
            if made:
                log.info("projected editions: %s", ", ".join(made))
        except Exception:  # never let the loop die
            log.exception("roll_forward failed")
        await asyncio.sleep(6 * 3600)


@asynccontextmanager
async def lifespan(_app):
    task = asyncio.create_task(_roll_loop())
    yield
    task.cancel()

DESCRIPTION = """
Read endpoints are public. Write endpoints need `Authorization: Bearer <token>`; the token's name is
recorded as the author of every change in the log (`GET /api/changes`).

The server keeps every conference rolling by itself: when a venue's last known deadline passes, it projects the
next edition (same weekday, one year later, marked estimated, author `auto`). The agent only has to confirm.

**Typical agent loop**
1. `GET /api/review-queue` → only what is due for a check (estimated info, or not checked for a while), most urgent first.
2. Look the venue up on its official site.
3. Either `PATCH /api/venues/{id}/editions/{year}` with only what changed (dates merge by `kind`+`label`),
   `PUT` a whole new edition, or `POST .../verify` if nothing changed.
4. Always send `source` (the page you read) and set `status: confirmed` only for officially announced facts.
"""

app = FastAPI(title="Venues API", version="1.0", description=DESCRIPTION,
              docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan)


def actor(authorization: str | None = Header(default=None)) -> str:
    if not TOKENS:
        raise HTTPException(503, "Write API disabled: VENUES_API_TOKENS is not set")
    tok = (authorization or "").removeprefix("Bearer ").removeprefix("bearer ").strip()
    for known, name in TOKENS.items():
        if tok and secrets.compare_digest(tok, known):
            return name
    raise HTTPException(401, "Missing or invalid bearer token")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _validate(model, data: dict) -> dict:
    try:
        return model.model_validate(data).model_dump(mode="json")
    except ValidationError as e:
        raise HTTPException(422, json.loads(e.json(include_url=False)))


def _enriched(vid: str | None = None) -> list[dict]:
    now = _now()
    eds: dict[str, list] = {}
    for e in store.editions(vid):
        eds.setdefault(e.pop("venue"), []).append(e)
    venues = [store.venue(vid)] if vid else store.venues()
    return [core.enrich(v, eds.get(v["id"], []), now) for v in venues if v]


def _need_venue(vid: str) -> dict:
    v = store.venue(vid)
    if not v:
        raise HTTPException(404, f"Unknown venue '{vid}'")
    return v


# ---------------------------------------------------------------- read

@app.get("/api/venues", tags=["read"], summary="All venues with editions and derived next/last dates")
def list_venues():
    return _enriched()


@app.get("/api/venues/{vid}", tags=["read"])
def get_venue(vid: str):
    _need_venue(vid)
    return _enriched(vid)[0]


@app.get("/api/changes", tags=["read"], summary="Change log, newest first")
def list_changes(limit: int = Query(100, le=500), before: int | None = None):
    return store.changes(limit, before)


@app.get("/api/review-queue", tags=["read"], summary="What needs checking now, most urgent first")
def review_queue(estimated_days: int = Query(7, description="Re-check editions with estimated info after this many days"),
                 confirmed_days: int = Query(30, description="Re-check fully confirmed editions after this many days"),
                 horizon_days: int = Query(400, description="Ignore editions whose next date is further away")):
    return core.review_queue(_enriched(), _now(), estimated_days, confirmed_days, horizon_days)


@app.post("/api/roll-forward", tags=["write"], summary="Project next editions now (also runs automatically every 6 h)")
def trigger_roll_forward(who: str = Depends(actor)):
    return {"projected": roll_forward()}


@app.get("/calendar.ics", tags=["read"], summary="iCalendar feed (download or subscribe)")
def calendar(request: Request,
             venues: str = Query("", description="Comma-separated ids; empty = all"),
             what: str = Query("deadlines,events", description="Any of deadlines, events, milestones"),
             estimated: bool = True, alarms: str = Query("7,1", description="Reminder days before deadlines"),
             name: str = "Venues"):
    ids = {x for x in venues.split(",") if x}
    data = [v for v in _enriched() if v["kind"] != "journal" and (not ids or v["id"] in ids)]
    days = [int(x) for x in alarms.split(",") if x.strip().isdigit()]
    body = ics.build(data, {x.strip() for x in what.split(",")}, estimated, days, name, request.url.hostname or "venues")
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'inline; filename="venues.ics"', "Cache-Control": "no-cache"})


# ---------------------------------------------------------------- write: venues

@app.post("/api/venues", tags=["write"], status_code=201)
def create_venue(body: VenueCreate, who: str = Depends(actor)):
    if store.venue(body.id):
        raise HTTPException(409, f"Venue '{body.id}' exists; use PATCH")
    data = body.model_dump(mode="json", exclude={"reason"})
    store.save_venue(data, who, "create", ["created"], body.reason)
    return _enriched(body.id)[0]


@app.patch("/api/venues/{vid}", tags=["write"], summary="Update venue metadata (description, examples, h5, …)")
def patch_venue(vid: str, body: VenuePatch, who: str = Depends(actor)):
    old = _need_venue(vid)
    new = _validate(Venue, {**old, **body.model_dump(mode="json", exclude_unset=True, exclude={"reason"})})
    lines = core.diff_fields(old, new)
    if lines:
        store.save_venue(new, who, "update", lines, body.reason)
    return _enriched(vid)[0]


@app.delete("/api/venues/{vid}", tags=["write"])
def delete_venue(vid: str, reason: str | None = None, who: str = Depends(actor)):
    _need_venue(vid)
    store.delete_venue(vid, who, reason)
    return {"deleted": vid}


# ---------------------------------------------------------------- write: editions

def _save_edition(vid: str, year: int, new: dict, who: str, source, reason):
    old = store.edition(vid, year)
    lines = core.diff_edition(old, new)
    if old is not None and not lines:
        store.mark_checked(vid, year, who, source, reason)
    else:
        store.save_edition(vid, new, who, "create" if old is None else "update", lines, source, reason)
    return next(e for e in _enriched(vid)[0]["editions"] if e["year"] == year)


@app.put("/api/venues/{vid}/editions/{year}", tags=["write"], summary="Create or fully replace an edition")
def put_edition(vid: str, year: int, body: EditionWrite, who: str = Depends(actor)):
    _need_venue(vid)
    new = _validate(Edition, {**body.model_dump(mode="json", exclude={"reason"}), "year": year})
    return _save_edition(vid, year, new, who, new.get("source"), body.reason)


@app.patch("/api/venues/{vid}/editions/{year}", tags=["write"], summary="Change parts of an edition")
def patch_edition(vid: str, year: int, body: EditionPatch, who: str = Depends(actor)):
    _need_venue(vid)
    old = store.edition(vid, year)
    if old is None:
        raise HTTPException(404, f"No edition {vid}/{year}; create it with PUT")
    merged = {**old, **body.model_dump(mode="json", exclude_unset=True, exclude={"reason", "dates"})}
    if body.dates is not None:
        by_key = {core.date_key(d): d for d in old.get("dates", [])}
        for p in body.dates:
            pd = p.model_dump(mode="json", exclude_unset=True, exclude={"remove"})
            k = core.date_key(pd)
            if p.remove:
                if k not in by_key:
                    raise HTTPException(404, f"No date ({p.kind}, {p.label!r}) in {vid}/{year}")
                by_key.pop(k)
            else:
                by_key[k] = {**by_key.get(k, {}), **pd}
        merged["dates"] = list(by_key.values())
    new = _validate(Edition, merged)
    return _save_edition(vid, year, new, who, body.source or old.get("source"), body.reason)


@app.post("/api/venues/{vid}/editions/{year}/verify", tags=["write"], summary="Record that you checked an edition and nothing changed")
def verify_edition(vid: str, year: int, body: Verify, who: str = Depends(actor)):
    if store.edition(vid, year) is None:
        raise HTTPException(404, f"No edition {vid}/{year}")
    store.mark_checked(vid, year, who, body.source, body.reason)
    return {"verified": f"{vid}/{year}"}


@app.delete("/api/venues/{vid}/editions/{year}", tags=["write"])
def delete_edition(vid: str, year: int, reason: str | None = None, who: str = Depends(actor)):
    if store.edition(vid, year) is None:
        raise HTTPException(404, f"No edition {vid}/{year}")
    store.delete_edition(vid, year, who, reason)
    return {"deleted": f"{vid}/{year}"}


# ---------------------------------------------------------------- site

@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True}


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(ROOT / "static" / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
