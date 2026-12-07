"""Auth flow, account management, CSRF/origin guard, rate limits."""
from __future__ import annotations

from conftest import HERMES, JSON, PASSWORD, last_token, signup

from app import mail


def register(c, email="ada@hsbi.de", password=PASSWORD, name="Ada"):
    return c.post("/api/auth/register", json={"email": email, "password": password, "name": name})


def test_register_domain_rules(client):
    r = register(client, email="eve@gmail.com")
    assert r.status_code == 400 and r.json()["detail"] == "Only hsbi.de addresses can register."
    assert register(client, email="eve@nothsbi.de").status_code == 400
    assert register(client, email="stud@stud.hsbi.de").status_code == 201
    assert register(client, email="not-an-email").status_code == 400
    r = register(client, email="short@hsbi.de", password="short")
    assert r.status_code == 400 and "10" in r.json()["detail"]
    assert mail.outbox and mail.outbox[-1]["to"] == "stud@stud.hsbi.de"
    assert "http://localhost:3000/verify?token=" in mail.outbox[-1]["body"]


def test_registration_closed(client, monkeypatch):
    from app.config import settings

    assert client.get("/api/meta").json()["registration_open"] is True
    monkeypatch.setattr(settings, "registration_open", False)
    assert client.get("/api/meta").json()["registration_open"] is False
    sent = len(mail.outbox)
    r = register(client, email="new@hsbi.de")
    assert r.status_code == 403 and r.json()["detail"] == "Registration is closed at the moment."
    assert len(mail.outbox) == sent


def test_login_before_and_after_verify(client):
    assert register(client).status_code == 201
    assert register(client).json() == {"ok": True}  # duplicate: same answer, no second account
    r = client.post("/api/auth/login", json={"email": "ada@hsbi.de", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["detail"] == "Please confirm your email address first."
    assert client.post("/api/auth/login", json={"email": "ada@hsbi.de", "password": "wrong password!"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "nobody@hsbi.de", "password": PASSWORD}).status_code == 401
    assert client.get("/api/me").status_code == 401

    tok = last_token("verify")
    r = client.post("/api/auth/verify", json={"token": tok})
    assert r.status_code == 200
    me = r.json()
    assert set(me) == {"id", "email", "name", "role", "created_at", "calendar_url", "check_days", "demo"}
    assert me["role"] == "user" and me["calendar_url"].startswith("http://localhost:3000/cal/")
    assert client.cookies.get("cb_session")
    assert client.get("/api/me").json()["email"] == "ada@hsbi.de"
    assert client.post("/api/auth/verify", json={"token": tok}).status_code == 400  # single use

    assert client.post("/api/auth/logout", headers=JSON).status_code == 200
    assert client.get("/api/me").status_code == 401
    r = client.post("/api/auth/login", json={"email": "ADA@hsbi.de", "password": PASSWORD})
    assert r.status_code == 200 and client.get("/api/me").status_code == 200


def test_resend_and_existing_verified(client):
    register(client)
    n = len(mail.outbox)
    assert client.post("/api/auth/resend", json={"email": "ada@hsbi.de"}).json() == {"ok": True}
    assert client.post("/api/auth/resend", json={"email": "ghost@hsbi.de"}).json() == {"ok": True}
    assert len(mail.outbox) == n + 1
    client.post("/api/auth/verify", json={"token": last_token("verify")})
    assert register(client).status_code == 201
    assert "already have" in mail.outbox[-1]["subject"]


def test_admin_emails(client):
    assert signup(client, email="boss@hsbi.de", name="Boss")["role"] == "admin"


def test_forgot_and_reset(client):
    other = __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient(client.app)
    signup(client)
    other.post("/api/auth/login", json={"email": "ada@hsbi.de", "password": PASSWORD})
    assert other.get("/api/me").status_code == 200
    assert client.post("/api/auth/forgot", json={"email": "ghost@hsbi.de"}).json() == {"ok": True}
    assert client.post("/api/auth/forgot", json={"email": "ada@hsbi.de"}).json() == {"ok": True}
    tok = last_token("reset")
    assert client.post("/api/auth/reset", json={"token": tok, "password": "short"}).status_code == 400
    r = client.post("/api/auth/reset", json={"token": tok, "password": "a brand new password"})
    assert r.status_code == 200 and r.json()["email"] == "ada@hsbi.de"
    assert client.get("/api/me").status_code == 200
    assert other.get("/api/me").status_code == 401  # other sessions revoked
    assert client.post("/api/auth/reset", json={"token": tok, "password": "another new password"}).status_code == 400
    assert client.post("/api/auth/login", json={"email": "ada@hsbi.de", "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "ada@hsbi.de", "password": "a brand new password"}).status_code == 200


def test_change_password_and_profile_name(user_client):
    c = user_client
    r = c.post("/api/auth/change-password", json={"old_password": "nope nope nope", "new_password": "x" * 12})
    assert r.status_code == 400
    r = c.post("/api/auth/change-password", json={"old_password": PASSWORD, "new_password": "new password 123"})
    assert r.status_code == 200
    assert c.get("/api/me").status_code == 200  # current session kept
    assert c.patch("/api/me", json={"name": "  Ada   Lovelace "}).json()["name"] == "Ada Lovelace"
    c.post("/api/auth/logout", headers=JSON)
    assert c.post("/api/auth/login", json={"email": "ada@hsbi.de", "password": "new password 123"}).status_code == 200


def test_check_days_setting(user_client):
    c = user_client
    assert c.get("/api/me").json()["check_days"] == 3  # default
    assert c.get("/api/session").json()["user"]["check_days"] == 3
    for days in (7, 1, 3):
        r = c.patch("/api/me", json={"check_days": days})
        assert r.status_code == 200 and r.json()["check_days"] == days
        assert c.get("/api/me").json()["check_days"] == days
    for bad in (0, 2, 5, 14, -1, 3.5, "3", True, "weekly"):
        assert c.patch("/api/me", json={"check_days": bad}).status_code == 422, bad
    assert c.get("/api/me").json()["check_days"] == 3
    # name and interval are independent
    c.patch("/api/me", json={"check_days": 7})
    r = c.patch("/api/me", json={"name": "Ada L."}).json()
    assert r["name"] == "Ada L." and r["check_days"] == 7
    assert c.patch("/api/me", json={}).json()["check_days"] == 7
    assert c.patch("/api/me", json={"name": "   "}).status_code == 400


def test_check_days_column_added_to_existing_table():
    """Databases created before the setting existed get the column (default 3) on the next start."""
    from sqlalchemy import text

    from app import db
    with db.engine.begin() as conn:
        conn.execute(text("ALTER TABLE users DROP COLUMN check_days"))
    db.init_db()
    with db.engine.connect() as conn:
        default = conn.execute(text("SELECT column_default FROM information_schema.columns "
                                    "WHERE table_name = 'users' AND column_name = 'check_days'")).scalar_one()
    assert default.startswith("3")


def test_rotate_calendar(user_client):
    old = user_client.get("/api/me").json()["calendar_url"]
    new = user_client.post("/api/me/calendar/rotate", headers=JSON).json()["calendar_url"]
    assert new != old and new.endswith(".ics")


def test_delete_account(user_client):
    c = user_client
    c.put("/api/me/board/acl", json={"status": "following"})
    c.post("/api/me/profile/notes", json={"text": "likes RAG"})
    assert c.request("DELETE", "/api/me", json={"password": "wrong password"}).status_code == 400
    assert c.request("DELETE", "/api/me", json={"password": PASSWORD}).status_code == 200
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/auth/login", json={"email": "ada@hsbi.de", "password": PASSWORD}).status_code == 401
    from sqlalchemy import func, select

    from app import db
    with db.engine.connect() as conn:
        for t in (db.users, db.sessions, db.board_items, db.profiles):
            assert conn.execute(select(func.count()).select_from(t)).scalar_one() == 0


def test_rate_limit_login(client):
    codes = [client.post("/api/auth/login", json={"email": "x@hsbi.de", "password": "whatever123"}).status_code
             for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_rate_limiter_memory_cap_evicts_stale_keys(monkeypatch):
    """The memory cap really frees memory: stale keys first, then the least recently hit ones (#3)."""
    from app import security
    clock = [1000.0]
    monkeypatch.setattr(security.time, "monotonic", lambda: clock[0])
    rl = security.RateLimiter(max_keys=10)
    for i in range(9):
        assert rl.hit(f"old{i}", 5, 60)
    assert rl.hit("hourly", 5, 3600)  # its window is still running below
    clock[0] += 61  # the 60 s windows have passed
    assert rl.hit("new", 5, 60)  # 11 keys > cap
    assert set(rl._hits) == {"hourly", "new"} and set(rl._windows) == {"hourly", "new"}

    for i in range(9):  # only fresh keys: the least recently hit go until a fifth of the cap is free
        clock[0] += 1
        assert rl.hit(f"k{i}", 5, 60)
    assert set(rl._hits) == {f"k{i}" for i in range(1, 9)}

    for _ in range(5):  # limits still apply to keys that are kept
        rl.hit("k8", 5, 60)
    assert rl.hit("k8", 5, 60) is False


def test_csrf_guard(user_client):
    c = user_client
    # wrong Origin -> 403
    r = c.put("/api/me/board/acl", json={"status": "following"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    # right Origin -> fine
    r = c.put("/api/me/board/acl", json={"status": "following"}, headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 200
    # cookie + non-JSON content type -> 415
    r = c.post("/api/auth/logout", content=b"x=1", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 415
    r = c.request("DELETE", "/api/me/board/acl")
    assert r.status_code == 415
    assert c.get("/api/me").status_code == 200  # safe methods are never blocked
    # bearer requests are exempt (even cross-origin, even with a form body)
    r = c.post("/api/roll-forward", headers={**HERMES, "Origin": "https://evil.example"})
    assert r.status_code == 200
