"""Registration, login, password reset, the account itself, and the personal calendar feed."""
from __future__ import annotations

import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select

from . import auth, db, mail
from .catalog import enriched
from .config import settings
from .models import (ChangePasswordIn, EmailIn, LoginIn, MePatch, PasswordIn, RegisterIn, ResetIn, TokenIn, User)
from .routes_catalogue import ics_response
from .security import check_password_strength, hash_password, needs_rehash, rate_limit, verify_password

router = APIRouter(tags=["account"])
OK = {"ok": True}
AUTH_LIMIT, AUTH_WINDOW = 10, 60


def _limit(request: Request, email: str) -> None:
    rate_limit(f"auth:{auth.client_ip(request)}:{email}", AUTH_LIMIT, AUTH_WINDOW,
               "Too many attempts. Please wait a minute and try again.")


def _send_verification(bg: BackgroundTasks, user: dict) -> None:
    tok = auth.issue_email_token(user["id"], "verify")
    bg.add_task(mail.verification, user["email"], user["name"], f"{settings.public_base}/verify?token={tok}")


def _login(user: dict, request: Request, response: Response) -> dict:
    values = {"last_login_at": db.utcnow()}
    if auth.is_admin_email(user["email"]) and user["role"] != "admin":
        values["role"] = "admin"
    user = auth.update_user(user["id"], **values)
    auth.create_session(user, response, request)
    return auth.user_out(user)


# ---------------------------------------------------------------- auth

@router.get("/api/meta")
def meta():
    """Public facts the site needs before anyone signs in."""
    owner = None
    if settings.demo_mode and settings.demo_owner_email:
        u = auth.get_user_by_email(settings.demo_owner_email)
        owner = u["name"] if u and u["verified_at"] is not None else None
    return {"registration_open": settings.registration_open, "demo": settings.demo_mode, "owner": owner}


@router.post("/api/auth/register", status_code=201)
def register(body: RegisterIn, request: Request, bg: BackgroundTasks):
    if not settings.registration_open:
        raise HTTPException(403, "Registration is closed at the moment.")
    email = auth.normalise_email(body.email)
    _limit(request, email)
    if not auth.domain_allowed(email):
        raise HTTPException(400, auth.domain_message())
    check_password_strength(body.password)
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(400, "Please enter your name.")
    existing = auth.get_user_by_email(email)
    if existing is None:
        created = auth.create_user(email, name, body.password)
        if created:
            _send_verification(bg, created)
            return OK
        existing = auth.get_user_by_email(email)  # lost a race
    else:
        hash_password(body.password)  # same work as a real registration (timing)
    if existing:
        if existing["verified_at"] is None:
            _send_verification(bg, existing)
        else:
            bg.add_task(mail.already_registered, existing["email"], existing["name"])
    return OK


@router.post("/api/auth/verify", response_model=User)
def verify(body: TokenIn, request: Request, response: Response):
    user = auth.consume_email_token(body.token, "verify")
    if not user:
        raise HTTPException(400, "This confirmation link is invalid or has expired. Request a new one.")
    if user["verified_at"] is None:
        user = auth.update_user(user["id"], verified_at=db.utcnow())
    return _login(user, request, response)


@router.post("/api/auth/resend")
def resend(body: EmailIn, request: Request, bg: BackgroundTasks):
    email = body.email.strip().lower()
    _limit(request, email)
    user = auth.get_user_by_email(email)
    if user and user["verified_at"] is None:
        _send_verification(bg, user)
    return OK


@router.post("/api/auth/login", response_model=User)
def login(body: LoginIn, request: Request, response: Response):
    email = body.email.strip().lower()
    _limit(request, email)
    user = auth.get_user_by_email(email)
    if not verify_password(user["password_hash"] if user else None, body.password):
        raise HTTPException(401, "Wrong email or password.")
    if user["verified_at"] is None:
        raise HTTPException(403, "Please confirm your email address first.")
    if needs_rehash(user["password_hash"]):
        auth.update_user(user["id"], password_hash=hash_password(body.password))
    return _login(user, request, response)


@router.post("/api/auth/logout")
def logout(request: Request, response: Response):
    tok = request.cookies.get(auth.COOKIE)
    if tok:
        auth.delete_session(auth.token_hash(tok))
    auth.clear_cookie(response)
    return OK


@router.post("/api/auth/forgot")
def forgot(body: EmailIn, request: Request, bg: BackgroundTasks):
    email = body.email.strip().lower()
    _limit(request, email)
    user = auth.get_user_by_email(email)
    if user:
        tok = auth.issue_email_token(user["id"], "reset")
        bg.add_task(mail.password_reset, user["email"], user["name"], f"{settings.public_base}/reset?token={tok}")
    return OK


@router.post("/api/auth/reset", response_model=User)
def reset(body: ResetIn, request: Request, response: Response):
    check_password_strength(body.password)
    user = auth.consume_email_token(body.token, "reset")
    if not user:
        raise HTTPException(400, "This reset link is invalid or has expired. Request a new one.")
    values = {"password_hash": hash_password(body.password)}
    if user["verified_at"] is None:  # the link proves the address
        values["verified_at"] = db.utcnow()
    user = auth.update_user(user["id"], **values)
    auth.delete_sessions(user["id"])
    return _login(user, request, response)


@router.post("/api/auth/change-password")
def change_password(body: ChangePasswordIn, request: Request, user: dict = Depends(auth.require_user)):
    if not verify_password(user["password_hash"], body.old_password):
        raise HTTPException(400, "Your current password is wrong.")
    check_password_strength(body.new_password)
    auth.update_user(user["id"], password_hash=hash_password(body.new_password))
    auth.delete_sessions(user["id"], keep=request.state.session_id)
    return OK


# ---------------------------------------------------------------- me

@router.get("/api/me", response_model=User)
def me(user: dict = Depends(auth.require_user)):
    return auth.user_out(user)


@router.patch("/api/me", response_model=User, summary="Change your name and/or how often your followed venues are checked")
def patch_me(body: MePatch, user: dict = Depends(auth.require_user)):
    values = {}
    if body.name is not None:
        values["name"] = " ".join(body.name.split())
        if not values["name"]:
            raise HTTPException(400, "Please enter your name.")
    if body.check_days is not None:
        values["check_days"] = body.check_days
    return auth.user_out(auth.update_user(user["id"], **values) if values else user)


@router.delete("/api/me")
def delete_me(body: PasswordIn, response: Response, user: dict = Depends(auth.require_user)):
    if not verify_password(user["password_hash"], body.password):
        raise HTTPException(400, "Password is wrong.")
    auth.delete_user(user["id"])
    auth.clear_cookie(response)
    return OK


@router.post("/api/me/calendar/rotate", response_model=User, tags=["calendar"])
def rotate_calendar(user: dict = Depends(auth.require_user)):
    return auth.user_out(auth.update_user(user["id"], calendar_token=secrets.token_urlsafe(24)))


@router.get("/cal/{token}.ics", tags=["calendar"], summary="Personal iCalendar feed of the venues a user follows")
def user_calendar(token: str,
                  what: str = Query("deadlines,events", description="Any of deadlines, events, milestones"),
                  estimated: bool = True, alarms: str = Query("7,1", description="Reminder days before deadlines")):
    user = auth.get_user_by_calendar_token(token) if 10 <= len(token) <= 100 else None
    if not user:
        raise HTTPException(404, "Unknown calendar")
    with db.engine.connect() as c:
        ids = set(c.execute(select(db.board_items.c.venue_id).where(db.board_items.c.user_id == user["id"],
                                                                    db.board_items.c.status == "following")).scalars())
    data = [v for v in enriched() if v["kind"] != "journal" and v["id"] in ids]
    return ics_response(data, what, estimated, alarms, "Callboard", "callboard.ics")
