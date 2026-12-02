"""Users, sessions, email tokens; FastAPI dependencies for who is calling; the CSRF guard."""
from __future__ import annotations

import re
import secrets
import uuid
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from . import db
from .config import settings
from .models import DEFAULT_CHECK_DAYS
from .security import hash_password, new_token, token_hash

COOKIE = "cb_session"
VERIFY_HOURS, RESET_HOURS = 48, 2
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


# ---------------------------------------------------------------- helpers

def normalise_email(email: str) -> str:
    e = email.strip().lower()
    if not EMAIL_RE.match(e):
        raise HTTPException(400, "Please enter a valid email address.")
    return e


def domain_allowed(email: str) -> bool:
    domain = email.rsplit("@", 1)[-1]
    return any(domain == d or domain.endswith("." + d) for d in settings.allowed_email_domains)


def domain_message() -> str:
    return f"Only {' / '.join(settings.allowed_email_domains)} addresses can register."


def is_admin_email(email: str) -> bool:
    return email.lower() in settings.admin_emails


# Temporary demo accounts (showcase mode) live under this reserved domain (RFC 2606).
DEMO_DOMAIN = "demo.invalid"


def is_demo(u) -> bool:
    m = u if isinstance(u, dict) else u._mapping
    return str(m["email"]).endswith("@" + DEMO_DOMAIN)


def user_out(u) -> dict:
    """Public shape of a user (contract `User`)."""
    m = u if isinstance(u, dict) else u._mapping
    return {"id": m["id"], "email": m["email"], "name": m["name"], "role": m["role"],
            "created_at": db.z(m["created_at"]), "calendar_url": f"{settings.public_base}/cal/{m['calendar_token']}.ics",
            "check_days": m["check_days"], "demo": is_demo(m)}


def actor_name(user: dict) -> str:
    return user["email"].split("@", 1)[0]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


# ---------------------------------------------------------------- users

def get_user(uid: str) -> dict | None:
    with db.engine.connect() as c:
        r = c.execute(select(db.users).where(db.users.c.id == uid)).first()
    return dict(r._mapping) if r else None


def get_user_by_email(email: str) -> dict | None:
    with db.engine.connect() as c:
        r = c.execute(select(db.users).where(db.users.c.email == email)).first()
    return dict(r._mapping) if r else None


def get_user_by_calendar_token(tok: str) -> dict | None:
    with db.engine.connect() as c:
        r = c.execute(select(db.users).where(db.users.c.calendar_token == tok)).first()
    return dict(r._mapping) if r else None


def create_user(email: str, name: str, password: str) -> dict | None:
    """None if the email is taken (race-safe)."""
    row = {"id": str(uuid.uuid4()), "email": email, "name": name, "password_hash": hash_password(password),
           "role": "admin" if is_admin_email(email) else "user", "verified_at": None, "created_at": db.utcnow(),
           "last_login_at": None, "calendar_token": secrets.token_urlsafe(24), "check_days": DEFAULT_CHECK_DAYS}
    try:
        with db.engine.begin() as c:
            c.execute(insert(db.users).values(**row))
    except IntegrityError:
        return None
    return row


def update_user(uid: str, **values) -> dict:
    with db.engine.begin() as c:
        r = c.execute(update(db.users).where(db.users.c.id == uid).values(**values).returning(*db.users.c)).first()
    if not r:
        raise HTTPException(401, "Your account no longer exists.")
    return dict(r._mapping)


def delete_user(uid: str) -> None:
    with db.engine.begin() as c:
        c.execute(delete(db.users).where(db.users.c.id == uid))  # cascades: sessions, tokens, board, profile


# ---------------------------------------------------------------- sessions

def create_session(user: dict, response: Response, request: Request | None = None) -> str:
    """Creates a session, sets its cookie, and returns the session id (the token's hash)."""
    tok, now = new_token(), db.utcnow()
    values = {"id": token_hash(tok), "user_id": user["id"], "created_at": now,
              "expires_at": now + timedelta(days=settings.session_days)}
    if request is not None:
        values["user_agent"] = (request.headers.get("user-agent") or "")[:300]
        values["ip"] = client_ip(request)
    with db.engine.begin() as c:
        c.execute(insert(db.sessions).values(**values))
    set_cookie(response, tok)
    return values["id"]


def set_cookie(response: Response, tok: str) -> None:
    response.set_cookie(COOKIE, tok, max_age=settings.session_days * 86400, httponly=True, samesite="lax",
                        secure=settings.cookie_secure, path="/")


def clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax", secure=settings.cookie_secure)


def delete_session(sid_hash: str) -> None:
    with db.engine.begin() as c:
        c.execute(delete(db.sessions).where(db.sessions.c.id == sid_hash))


def delete_sessions(uid: str, keep: str | None = None) -> None:
    q = delete(db.sessions).where(db.sessions.c.user_id == uid)
    if keep:
        q = q.where(db.sessions.c.id != keep)
    with db.engine.begin() as c:
        c.execute(q)


# ---------------------------------------------------------------- email tokens

def issue_email_token(uid: str, purpose: str) -> str:
    tok, now = new_token(), db.utcnow()
    hours = VERIFY_HOURS if purpose == "verify" else RESET_HOURS
    with db.engine.begin() as c:
        c.execute(insert(db.email_tokens).values(token_hash=token_hash(tok), user_id=uid, purpose=purpose,
                                                 created_at=now, expires_at=now + timedelta(hours=hours)))
    return tok


def consume_email_token(tok: str, purpose: str) -> dict | None:
    """Single use. Returns the user, or None when the token is unknown, used or expired."""
    now = db.utcnow()
    with db.engine.begin() as c:
        r = c.execute(update(db.email_tokens)
                      .where(db.email_tokens.c.token_hash == token_hash(tok), db.email_tokens.c.purpose == purpose,
                             db.email_tokens.c.used_at.is_(None), db.email_tokens.c.expires_at > now)
                      .values(used_at=now).returning(db.email_tokens.c.user_id)).first()
        if not r:
            return None
        if purpose == "reset":  # one reset link at a time
            c.execute(update(db.email_tokens).where(db.email_tokens.c.user_id == r.user_id,
                                                    db.email_tokens.c.purpose == "reset",
                                                    db.email_tokens.c.used_at.is_(None)).values(used_at=now))
        u = c.execute(select(db.users).where(db.users.c.id == r.user_id)).first()
    return dict(u._mapping) if u else None


# ---------------------------------------------------------------- dependencies

def current_user(request: Request, response: Response) -> dict | None:
    """The logged-in user (cookie), or None. Sessions are renewed when half their lifetime has passed."""
    if hasattr(request.state, "user"):
        return request.state.user
    request.state.user = None
    tok = request.cookies.get(COOKIE)
    if not tok or len(tok) > 200:
        return None
    sid, now = token_hash(tok), db.utcnow()
    with db.engine.connect() as c:
        r = c.execute(select(db.users, db.sessions.c.expires_at.label("session_expires_at"))
                      .join(db.sessions, db.sessions.c.user_id == db.users.c.id)
                      .where(db.sessions.c.id == sid, db.sessions.c.expires_at > now)).first()
    if not r:
        return None
    user = dict(r._mapping)
    lifetime = timedelta(days=settings.session_days)
    if user.pop("session_expires_at") - now < lifetime / 2:
        with db.engine.begin() as c:
            c.execute(update(db.sessions).where(db.sessions.c.id == sid).values(expires_at=now + lifetime))
        set_cookie(response, tok)
    request.state.user, request.state.session_id = user, sid
    return user


def require_user(user: dict | None = Depends(current_user)) -> dict:
    if not user:
        raise HTTPException(401, "Please log in.")
    return user


def require_admin(user: dict | None = Depends(current_user)) -> dict:
    if not user:
        raise HTTPException(401, "Please log in.")
    if user["role"] != "admin":
        raise HTTPException(403, "Admins only.")
    return user


def bearer_token(request: Request) -> str | None:
    h = request.headers.get("authorization") or ""
    scheme, _, tok = h.partition(" ")
    return tok.strip() if scheme.lower() == "bearer" and tok.strip() else None


def maintainer_name(tok: str) -> str | None:
    for known, name in settings.maintainer_tokens.items():
        if secrets.compare_digest(tok.encode(), known.encode()):
            return name
    return None


def writer(request: Request, user: dict | None = Depends(current_user)) -> str:
    """Admin cookie or maintainer bearer token. Returns the actor name for the change log."""
    tok = bearer_token(request)
    if tok is not None:
        name = maintainer_name(tok)
        if not name:
            raise HTTPException(401, "Invalid maintainer token.")
        return name
    if not user:
        raise HTTPException(401, "Log in as an admin, or send a maintainer token (Authorization: Bearer …).")
    if user["role"] != "admin":
        raise HTTPException(403, "Only admins and maintainers can change the shared catalogue.")
    return actor_name(user)


def writer_user_id(request: Request) -> str | None:
    """Id of the admin behind a cookie write (None for maintainer tokens)."""
    u = getattr(request.state, "user", None)
    return None if bearer_token(request) or not u else u["id"]


# ---------------------------------------------------------------- CSRF guard (middleware)

async def csrf_guard(request: Request, call_next):
    if request.method in UNSAFE and bearer_token(request) is None:
        origin = request.headers.get("origin")
        if origin is not None and origin.rstrip("/").lower() != settings.public_origin:
            return JSONResponse({"detail": "Cross-site request blocked: Origin does not match this site."}, 403)
        if COOKIE in request.cookies:
            ctype = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                return JSONResponse({"detail": "Requests must be sent with Content-Type: application/json."}, 415)
    return await call_next(request)


# ---------------------------------------------------------------- housekeeping

def purge_expired() -> None:
    now = db.utcnow()
    with db.engine.begin() as c:
        c.execute(delete(db.sessions).where(db.sessions.c.expires_at < now))
        c.execute(delete(db.email_tokens).where(db.email_tokens.c.expires_at < now - timedelta(days=1)))
        c.execute(delete(db.openalex_cache).where(db.openalex_cache.c.fetched_at < now - timedelta(days=2)))
        # demo accounts expire (their board, profile and sessions go with them)
        c.execute(delete(db.users).where(db.users.c.email.like(f"%@{DEMO_DOMAIN}"),
                                         db.users.c.created_at < now - timedelta(hours=settings.demo_hours)))
