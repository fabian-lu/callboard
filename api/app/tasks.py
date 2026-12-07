"""Task queue for the maintainer agent (Hermes). Payloads hold only short structured fields, never chat text."""
from __future__ import annotations

import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, insert, select, update

from . import db

PAYLOAD_KEYS = ("name", "url", "openalex_id", "note")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def clean(v: object, limit: int = 500) -> str | None:
    if v is None:
        return None
    s = " ".join(_CTRL.sub(" ", str(v)).split())
    return s[:limit] or None


def get_for_user(task_id: int, user_id: str) -> dict | None:
    with db.engine.connect() as c:
        r = c.execute(select(db.tasks).where(db.tasks.c.id == task_id, db.tasks.c.created_by == user_id)).first()
    return out(r) if r else None


def out(r) -> dict:
    m = r._mapping
    return {"id": m["id"], "kind": m["kind"], "venue_id": m["venue_id"],
            "payload": {k: m["payload"].get(k) for k in PAYLOAD_KEYS}, "status": m["status"],
            "result": m["result"], "created_at": db.z(m["created_at"]), "updated_at": db.z(m["updated_at"])}


def create(kind: str, venue_id: str | None, payload: dict, created_by: str | None) -> dict:
    now = db.utcnow()
    with db.engine.begin() as c:
        r = c.execute(insert(db.tasks).values(
            kind=kind, venue_id=venue_id, payload={k: clean(payload.get(k)) for k in PAYLOAD_KEYS}, status="open",
            created_by=created_by, created_at=now, updated_at=now).returning(*db.tasks.c)).first()
    return out(r)


def open_task(kind: str, venue_id: str) -> dict | None:
    with db.engine.connect() as c:
        r = c.execute(select(db.tasks).where(db.tasks.c.kind == kind, db.tasks.c.venue_id == venue_id,
                                             db.tasks.c.status == "open").order_by(db.tasks.c.id).limit(1)).first()
    return out(r) if r else None


def count_recent(user_id: str, kind: str, hours: int = 24) -> int:
    with db.engine.connect() as c:
        return c.execute(select(func.count()).select_from(db.tasks).where(
            db.tasks.c.created_by == user_id, db.tasks.c.kind == kind,
            db.tasks.c.created_at > db.utcnow() - timedelta(hours=hours))).scalar_one()


def listing(status: str | None = "open", created_by: str | None = None, newest_first: bool = False) -> list[dict]:
    q = select(db.tasks)
    if status:
        q = q.where(db.tasks.c.status == status)
    if created_by:
        q = q.where(db.tasks.c.created_by == created_by)
    q = q.order_by(db.tasks.c.id.desc() if newest_first else db.tasks.c.id)
    with db.engine.connect() as c:
        return [out(r) for r in c.execute(q.limit(500))]


def finish(task_id: int, status: str, result: str | None) -> dict:
    with db.engine.begin() as c:
        r = c.execute(update(db.tasks).where(db.tasks.c.id == task_id)
                      .values(status=status, result=result, updated_at=db.utcnow()).returning(*db.tasks.c)).first()
    if not r:
        raise HTTPException(404, f"No task {task_id}")
    return out(r)
