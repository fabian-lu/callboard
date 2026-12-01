"""Showcase mode: demo accounts, continue-as-owner, cleanup, and /api/session."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import update

from conftest import JSON, signup

from app import auth, db


def test_session_never_401(client):
    r = client.get("/api/session")
    assert r.status_code == 200 and r.json() == {"user": None}
    signup(client)
    assert client.get("/api/session").json()["user"]["email"] == "ada@hsbi.de"
    assert client.get("/api/session").json()["user"]["demo"] is False


def test_demo_off_by_default(client):
    assert client.get("/api/meta").json()["demo"] is False
    assert client.post("/api/demo/start", headers=JSON).status_code == 404
    assert client.post("/api/demo/owner", headers=JSON).status_code == 404


def test_demo_start_and_end(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "demo_mode", True)
    r = client.post("/api/demo/start", headers=JSON)
    assert r.status_code == 200, r.text
    me = client.get("/api/session").json()["user"]
    assert me["demo"] is True and me["email"].endswith("@demo.invalid") and me["role"] == "user"
    profile = client.get("/api/me/profile").json()
    assert profile["onboarded_at"] is None  # the demo starts with the welcome interview
    assert client.post("/api/demo/end", headers=JSON).status_code == 200
    assert client.get("/api/session").json() == {"user": None}
    assert auth.get_user_by_email(me["email"]) is None


def test_continue_as_owner(client, monkeypatch):
    from app.config import settings

    signup(client, email="owner@hsbi.de", name="Owner")
    client.post("/api/auth/logout", headers=JSON)
    client.cookies.clear()
    monkeypatch.setattr(settings, "demo_mode", True)
    assert client.get("/api/meta").json()["owner"] is None
    monkeypatch.setattr(settings, "demo_owner_email", "owner@hsbi.de")
    assert client.get("/api/meta").json() == {"registration_open": True, "demo": True, "owner": "Owner"}
    r = client.post("/api/demo/owner", headers=JSON)
    assert r.status_code == 200 and r.json()["email"] == "owner@hsbi.de"
    assert client.get("/api/session").json()["user"]["demo"] is False
    assert client.post("/api/demo/end", headers=JSON).status_code == 400  # a real account is never deleted here


def test_demo_accounts_expire(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "demo_mode", True)
    client.post("/api/demo/start", headers=JSON)
    email = client.get("/api/session").json()["user"]["email"]
    auth.purge_expired()
    assert auth.get_user_by_email(email) is not None
    with db.engine.begin() as c:
        c.execute(update(db.users).where(db.users.c.email == email).values(created_at=db.utcnow() - timedelta(hours=25)))
    auth.purge_expired()
    assert auth.get_user_by_email(email) is None
