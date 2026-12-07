"""Per-user data: board, research profile, the user's tasks."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from starlette.concurrency import run_in_threadpool

from . import backlog, db, extract, paper_url, profiles, tasks
from .auth import require_user
from .catalog import need_venue
from .external import SHAPE_ERRORS, malformed, s2
from .models import (AuthorResolveIn, BoardImport, BoardItem, BoardPut, NoteIn, Profile, ProfileImport, ProfilePatch,
                     S2Author, Task)
from .security import rate_limit

router = APIRouter()


# ---------------------------------------------------------------- board

def _item(r) -> dict:
    m = r._mapping
    return {"venue_id": m["venue_id"], "status": m["status"], "priority": m["priority"], "note": m["note"],
            "added_by": m["added_by"], "created_at": db.z(m["created_at"]), "updated_at": db.z(m["updated_at"])}


@router.get("/api/me/board", response_model=list[BoardItem], tags=["board"])
def get_board(user: dict = Depends(require_user)):
    with db.engine.connect() as c:
        rows = c.execute(select(db.board_items).where(db.board_items.c.user_id == user["id"])
                         .order_by(db.board_items.c.created_at, db.board_items.c.venue_id)).all()
    return [_item(r) for r in rows]


@router.put("/api/me/board/{venue_id}", response_model=BoardItem, tags=["board"],
            summary="Follow/hide a venue. Omitted fields keep their current value; null clears.")
def put_board(venue_id: str, body: BoardPut, user: dict = Depends(require_user)):
    need_venue(venue_id)
    now, sent = db.utcnow(), body.model_dump(exclude_unset=True)
    values = {"user_id": user["id"], "venue_id": venue_id, "status": body.status, "priority": body.priority,
              "note": body.note, "added_by": body.added_by or "user", "created_at": now, "updated_at": now}
    stmt = pg_insert(db.board_items).values(**values)
    update_cols = {"status": stmt.excluded.status, "updated_at": stmt.excluded.updated_at}
    for f in ("priority", "note", "added_by"):
        if f in sent and (f != "added_by" or body.added_by):
            update_cols[f] = getattr(stmt.excluded, f)
    stmt = stmt.on_conflict_do_update(index_elements=[db.board_items.c.user_id, db.board_items.c.venue_id],
                                      set_=update_cols).returning(*db.board_items.c)
    with db.engine.begin() as c:
        out = _item(c.execute(stmt).first())
    if body.status == "following":
        backlog.promote_on_follow(venue_id, user["id"])
    return out


@router.delete("/api/me/board/{venue_id}", tags=["board"])
def delete_board(venue_id: str, user: dict = Depends(require_user)):
    with db.engine.begin() as c:
        c.execute(delete(db.board_items).where(db.board_items.c.user_id == user["id"],
                                               db.board_items.c.venue_id == venue_id))
    return {"ok": True}


@router.post("/api/me/board/import", tags=["board"], summary="Follow all existing venue ids not yet on the board")
def import_board(body: BoardImport, user: dict = Depends(require_user)):
    ids = list(dict.fromkeys(i for i in body.venue_ids if isinstance(i, str)))
    if not ids:
        return {"imported": 0}
    now = db.utcnow()
    with db.engine.begin() as c:
        existing = set(c.execute(select(db.venues.c.id).where(db.venues.c.id.in_(ids))).scalars())
        rows = [{"user_id": user["id"], "venue_id": i, "status": "following", "priority": None, "note": None,
                 "added_by": "user", "created_at": now, "updated_at": now} for i in ids if i in existing]
        if not rows:
            return {"imported": 0}
        res = c.execute(pg_insert(db.board_items).values(rows).on_conflict_do_nothing()
                        .returning(db.board_items.c.venue_id)).all()
    for r in res:
        backlog.promote_on_follow(r[0], user["id"])
    return {"imported": len(res)}


# ---------------------------------------------------------------- profile

class ExtractIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(max_length=300)
    data_base64: str = Field(max_length=36_000_000)  # ~25 MB file


class FetchPaperIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=4, max_length=600)


@router.post("/api/me/extract-text", tags=["assistant"], summary="Text of an uploaded paper (PDF, .docx, .txt, .md, .tex) for the assistant")
async def extract_text(body: ExtractIn, user: dict = Depends(require_user)):
    rate_limit(f"extract:{user['id']}", 30, 3600, "Too many uploads. Please wait a bit.")
    return await run_in_threadpool(extract.extract, body.filename, body.data_base64)


@router.post("/api/me/fetch-paper", tags=["assistant"], summary="Read title, abstract and text from an arXiv link, OpenReview URL, DOI or PDF URL")
async def fetch_paper_from_url(body: FetchPaperIn, user: dict = Depends(require_user)):
    rate_limit(f"fetchpaper:{user['id']}", 40, 3600, "Too many paper fetches. Please wait a bit.")
    return await paper_url.fetch_paper(body.url)


@router.get("/api/me/profile", response_model=Profile, tags=["profile"])
def get_profile(user: dict = Depends(require_user)):
    return profiles.load(user["id"])


@router.patch("/api/me/profile", response_model=Profile, tags=["profile"],
              summary="Change top-level fields (not assistant_notes/derived/publications); preferences/links are merged")
def patch_profile(body: ProfilePatch, user: dict = Depends(require_user)):
    return profiles.patch(user["id"], body.model_dump(mode="json", exclude_unset=True))


@router.post("/api/me/profile/notes", response_model=Profile, tags=["profile"])
def add_note(body: NoteIn, user: dict = Depends(require_user)):
    return profiles.add_note(user["id"], body.text)


@router.delete("/api/me/profile/notes/{note_id}", response_model=Profile, tags=["profile"])
def delete_note(note_id: str, user: dict = Depends(require_user)):
    return profiles.delete_note(user["id"], note_id)


@router.post("/api/me/profile/resolve-author", tags=["profile"],
             summary="Resolve a researcher across Google Scholar, OpenAlex, Semantic Scholar and ORCID")
async def resolve_author(body: AuthorResolveIn, user: dict = Depends(require_user)):
    rate_limit(f"resolve:{user['id']}", 30, 3600, "Too many profile lookups; please try again later.")
    return await profiles.resolve_author(body.model_dump(mode="json", exclude_unset=True), fallback_name=user.get("name"))


@router.post("/api/me/profile/import", response_model=Profile, tags=["profile"],
             summary="Import publications from OpenAlex (by ORCID or OpenAlex author id) and/or Semantic Scholar, and save profile links")
async def import_profile(body: ProfileImport, user: dict = Depends(require_user)):
    if not (body.orcid or body.openalex_id or body.semantic_scholar_id):
        raise HTTPException(400, "Give an ORCID iD, an OpenAlex author id, or a Semantic Scholar author id.")
    orcid = profiles.parse_orcid(body.orcid) if body.orcid else None
    oa_id = profiles.parse_openalex_author(body.openalex_id) if body.openalex_id else None
    s2_id = profiles.parse_s2_id(body.semantic_scholar_id) if body.semantic_scholar_id else None
    scholar_parsed = profiles.parse_scholar_url(body.google_scholar_url) if body.google_scholar_url else None
    scholar_url = scholar_parsed[0] if scholar_parsed else (body.google_scholar_url.strip() if body.google_scholar_url else None)

    rate_limit(f"import:{user['id']}", 15, 3600, "Too many imports; please try again in an hour.")
    pubs, topics, links = [], None, {}
    if scholar_url:
        links["google_scholar"] = scholar_url
    if body.homepage:
        links["homepage"] = body.homepage.strip()
    if oa_id:
        try:
            aid, found_orcid, oa_pubs, topics = await profiles.fetch_openalex_by_id(oa_id, user)
        except SHAPE_ERRORS as e:
            raise malformed("OpenAlex", e)
        pubs += oa_pubs
        links["openalex"] = aid
        if orcid or found_orcid:
            links["orcid"] = orcid or found_orcid
    elif orcid:
        try:
            aid, oa_pubs, topics = await profiles.fetch_openalex(orcid, user)
        except SHAPE_ERRORS as e:
            raise malformed("OpenAlex", e)
        pubs += oa_pubs
        links.update(orcid=orcid, openalex=aid)
    if s2_id:
        try:
            pubs += await profiles.fetch_s2(s2_id)
        except SHAPE_ERRORS as e:
            raise malformed("Semantic Scholar", e)
        links["semantic_scholar"] = s2_id
    return await run_in_threadpool(profiles.merge_import, user["id"], pubs, topics, links)


@router.get("/api/me/profile/s2-search", response_model=list[S2Author], tags=["profile"])
async def s2_search(name: str = Query(min_length=2, max_length=100), user: dict = Depends(require_user)):
    rate_limit(f"s2search:{user['id']}", 30, 3600, "Too many searches; please try again later.")
    data = await s2("/author/search", {"query": name, "fields": "name,affiliations,paperCount,url", "limit": 8})
    try:
        return [{"author_id": str(a["authorId"]), "name": a.get("name") or "",
                 "affiliations": [str(x) for x in a.get("affiliations") or []],
                 "paper_count": a.get("paperCount"), "url": a.get("url")}
                for a in (data.get("data") or [])[:8] if a.get("authorId")]
    except SHAPE_ERRORS as e:
        raise malformed("Semantic Scholar", e)


# ---------------------------------------------------------------- tasks the user caused

@router.get("/api/me/tasks", response_model=list[Task], tags=["tasks"])
def my_tasks(user: dict = Depends(require_user)):
    return tasks.listing(status=None, created_by=user["id"], newest_first=True)


@router.get("/api/me/tasks/{task_id}", response_model=Task, tags=["tasks"])
def my_task(task_id: int, user: dict = Depends(require_user)):
    t = tasks.get_for_user(task_id, user["id"])
    if not t:
        raise HTTPException(404, "Task not found.")
    return t
