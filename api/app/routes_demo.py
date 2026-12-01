"""Session lookup without 401, and the showcase mode (DEMO_MODE).

GET /api/session answers 200 whether or not someone is signed in, so a site behind
basic auth never sees a 401 from the app (browsers treat any 401 as "wrong site
password" and ask again).

With DEMO_MODE on (only behind basic auth), signed-out visitors can start a demo:
a temporary account under @demo.invalid, signed in at once, deleted after
DEMO_HOURS together with its board and profile. With DEMO_OWNER_EMAIL set, they
can also continue as that account without its password.
"""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from . import auth, db
from .config import settings
from .models import User
from .security import rate_limit

router = APIRouter()
OK = {"ok": True}


@router.get("/api/session")
def session(user: dict | None = Depends(auth.current_user)):
    """The signed-in user, or null. Never 401."""
    return {"user": auth.user_out(user) if user else None}


def _demo_on() -> None:
    if not settings.demo_mode:
        raise HTTPException(404, "Not found")


@router.post("/api/demo/start", response_model=User, tags=["demo"])
def start_demo(request: Request, response: Response):
    """A fresh temporary account, signed in, that has not done the welcome interview yet."""
    _demo_on()
    rate_limit(f"demo:{auth.client_ip(request)}", 30, 3600, "Too many demos from here; try again later.")
    user = None
    for _ in range(3):
        user = auth.create_user(f"demo-{secrets.token_hex(5)}@{auth.DEMO_DOMAIN}", "Demo researcher", secrets.token_urlsafe(24))
        if user:
            break
    if not user:
        raise HTTPException(500, "Could not create a demo account.")
    user = auth.update_user(user["id"], verified_at=db.utcnow())
    auth.create_session(user, response, request)
    return auth.user_out(user)


@router.post("/api/demo/owner", response_model=User, tags=["demo"])
def continue_as_owner(request: Request, response: Response):
    """Sign in as the owner's account (DEMO_OWNER_EMAIL) without a password."""
    _demo_on()
    user = auth.get_user_by_email(settings.demo_owner_email) if settings.demo_owner_email else None
    if not user or user["verified_at"] is None:
        raise HTTPException(404, "Not found")
    auth.create_session(user, response, request)
    return auth.user_out(user)


@router.post("/api/demo/end", tags=["demo"])
def end_demo(response: Response, user: dict = Depends(auth.require_user)):
    """Delete the current demo account (board, profile, sessions) and sign out."""
    if not auth.is_demo(user):
        raise HTTPException(400, "Only demo accounts can be ended this way.")
    auth.delete_user(user["id"])
    auth.clear_cookie(response)
    return OK
