"""Task queue for maintainers (Hermes) and admin overviews."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from . import db, tasks
from .auth import require_admin, writer
from .models import Task, TaskUpdate

router = APIRouter()


@router.get("/api/maint/tasks", response_model=list[Task], tags=["maintainer"], summary="Task queue, oldest first")
def list_tasks(status: Literal["open", "done", "failed", "all"] = Query("open"), who: str = Depends(writer)):
    return tasks.listing(status=None if status == "all" else status)


@router.post("/api/maint/tasks/{task_id}", response_model=Task, tags=["maintainer"], summary="Close a task")
def finish_task(task_id: int, body: TaskUpdate, who: str = Depends(writer)):
    return tasks.finish(task_id, body.status, body.result)


@router.get("/api/admin/users", tags=["admin"])
def admin_users(admin: dict = Depends(require_admin)):
    following = (select(db.board_items.c.user_id, func.count().label("n"))
                 .where(db.board_items.c.status == "following").group_by(db.board_items.c.user_id).subquery())
    q = (select(db.users, func.coalesce(following.c.n, 0).label("following"))
         .outerjoin(following, following.c.user_id == db.users.c.id).order_by(db.users.c.created_at))
    with db.engine.connect() as c:
        rows = c.execute(q).all()
    return [{"id": r.id, "email": r.email, "name": r.name, "role": r.role, "verified": r.verified_at is not None,
             "created_at": db.z(r.created_at), "last_login_at": db.z(r.last_login_at), "following": r.following}
            for r in rows]


@router.get("/api/admin/stats", tags=["admin"])
def admin_stats(admin: dict = Depends(require_admin)):
    def count(table, *where):
        return select(func.count()).select_from(table).where(*where).scalar_subquery()
    q = select(
        count(db.users).label("users"),
        count(db.users, db.users.c.verified_at.is_not(None)).label("verified_users"),
        count(db.venues).label("venues"),
        count(db.venues, db.venues.c.data["review_status"].astext == "proposed").label("proposed_venues"),
        count(db.tasks, db.tasks.c.status == "open").label("open_tasks"),
        count(db.board_items, db.board_items.c.status == "following").label("follows"),
    )
    with db.engine.connect() as c:
        return dict(c.execute(q).one()._mapping)
