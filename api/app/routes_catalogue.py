"""Shared catalogue: v1 read/write endpoints. Writes need an admin cookie or a maintainer token."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import ValidationError

from . import core, ics, source_check
from .auth import bearer_token, current_user, writer, writer_user_id
from .catalog import enriched, followed_intervals, need_venue, now, roll_forward
from .config import settings
from .db import store
from .models import Edition, EditionPatch, EditionWrite, Venue, VenueCreate, VenuePatch, Verify

router = APIRouter()


def _validate(model, data: dict) -> dict:
    try:
        return model.model_validate(data).model_dump(mode="json")
    except ValidationError as e:
        raise HTTPException(422, json.loads(e.json(include_url=False)))


# ---------------------------------------------------------------- read

@router.get("/api/venues", tags=["read"], summary="All venues with editions and derived next/last dates (+ `my` when logged in)")
def list_venues(user: dict | None = Depends(current_user)):
    return enriched(user=user)


@router.get("/api/venues/{vid}", tags=["read"])
def get_venue(vid: str, user: dict | None = Depends(current_user)):
    need_venue(vid)
    return enriched(vid, user)[0]


@router.get("/api/changes", tags=["read"], summary="Change log, newest first")
def list_changes(limit: int = Query(100, ge=1, le=500), before: int | None = None):
    return store.changes(limit, before)


@router.get("/api/review-queue", tags=["read"], summary="What needs checking now, most urgent first")
def review_queue(request: Request,
                 estimated_days: int = Query(7, description="Re-check editions with estimated info after this many days"),
                 confirmed_days: int = Query(30, description="Re-check fully confirmed editions after this many days"),
                 horizon_days: int = Query(400, description="Ignore editions whose next date is further away"),
                 followed: bool = Query(False, description="Only venues at least one user follows, each due after the shortest "
                                        "update interval among its followers (replaces estimated_days/confirmed_days). "
                                        "Admin cookie or maintainer token."),
                 user: dict | None = Depends(current_user)):
    intervals = None
    if followed:
        writer(request, user)  # which venues people follow is not public
        intervals = followed_intervals()
    return core.review_queue(enriched(), now(), estimated_days, confirmed_days, horizon_days, intervals)


@router.post("/api/roll-forward", tags=["write"], summary="Project next editions now (also runs automatically every 6 h)")
def trigger_roll_forward(who: str = Depends(writer)):
    return {"projected": roll_forward()}


def ics_response(data: list[dict], what: str, estimated: bool, alarms: str, name: str, filename: str) -> Response:
    days = [int(x) for x in alarms.split(",") if x.strip().isdigit()]
    body = ics.build(data, {x.strip() for x in what.split(",")}, estimated, days, name, settings.public_host)
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'inline; filename="{filename}"', "Cache-Control": "no-cache"})


@router.get("/calendar.ics", tags=["read"], summary="iCalendar feed (download or subscribe)")
def calendar(venues: str = Query("", description="Comma-separated ids; empty = all"),
             what: str = Query("deadlines,events", description="Any of deadlines, events, milestones"),
             estimated: bool = True, alarms: str = Query("7,1", description="Reminder days before deadlines"),
             name: str = "Venues"):
    ids = {x for x in venues.split(",") if x}
    data = [v for v in enriched() if v["kind"] != "journal" and (not ids or v["id"] in ids)]
    return ics_response(data, what, estimated, alarms, name, "venues.ics")


# ---------------------------------------------------------------- write: venues

@router.post("/api/venues", tags=["write"], status_code=201)
def create_venue(body: VenueCreate, request: Request, who: str = Depends(writer)):
    if store.venue(body.id):
        raise HTTPException(409, f"Venue '{body.id}' exists; use PATCH")
    data = body.model_dump(mode="json", exclude={"reason"})
    data["added_by"] = data.get("added_by") or writer_user_id(request) or who
    store.save_venue(data, who, "create", ["created"], body.reason)
    return enriched(body.id)[0]


@router.patch("/api/venues/{vid}", tags=["write"], summary="Update venue metadata (description, examples, h5, …)")
def patch_venue(vid: str, body: VenuePatch, who: str = Depends(writer)):
    old = need_venue(vid)
    patch_data = body.model_dump(mode="json", exclude_unset=True, exclude={"reason"})
    if (
        "review_status" not in patch_data
        and old.get("review_status") in ("proposed", "backlog")
        and (patch_data.get("scope") and patch_data.get("scope") != "Not researched yet.")
    ):
        patch_data["review_status"] = "curated"
    new = _validate(Venue, {**old, **patch_data})
    lines = core.diff_fields(old, new)
    if lines:
        store.save_venue(new, who, "update", lines, body.reason)
    return enriched(vid)[0]


@router.delete("/api/venues/{vid}", tags=["write"])
def delete_venue(vid: str, reason: str | None = None, who: str = Depends(writer)):
    need_venue(vid)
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
    return next(e for e in enriched(vid)[0]["editions"] if e["year"] == year)


@router.put("/api/venues/{vid}/editions/{year}", tags=["write"], summary="Create or fully replace an edition")
def put_edition(vid: str, year: int, body: EditionWrite, request: Request, who: str = Depends(writer)):
    need_venue(vid)
    old = store.edition(vid, year)
    new = _validate(Edition, {**body.model_dump(mode="json", exclude={"reason"}), "year": year})
    if bearer_token(request) is not None:
        source_check.verify_maintainer_confirmation(old, new, new.get("source"))
    return _save_edition(vid, year, new, who, new.get("source"), body.reason)


@router.patch("/api/venues/{vid}/editions/{year}", tags=["write"], summary="Change parts of an edition")
def patch_edition(vid: str, year: int, body: EditionPatch, request: Request, who: str = Depends(writer)):
    need_venue(vid)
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
    effective_source = body.source or new.get("source") or old.get("source")
    if bearer_token(request) is not None:
        source_check.verify_maintainer_confirmation(old, new, effective_source)
    return _save_edition(vid, year, new, who, effective_source, body.reason)


@router.post("/api/venues/{vid}/editions/{year}/verify", tags=["write"], summary="Record that you checked an edition and nothing changed")
def verify_edition(vid: str, year: int, body: Verify, who: str = Depends(writer)):
    if store.edition(vid, year) is None:
        raise HTTPException(404, f"No edition {vid}/{year}")
    store.mark_checked(vid, year, who, body.source, body.reason)
    return {"verified": f"{vid}/{year}"}


@router.delete("/api/venues/{vid}/editions/{year}", tags=["write"])
def delete_edition(vid: str, year: int, reason: str | None = None, who: str = Depends(writer)):
    if store.edition(vid, year) is None:
        raise HTTPException(404, f"No edition {vid}/{year}")
    store.delete_edition(vid, year, who, reason)
    return {"deleted": f"{vid}/{year}"}
