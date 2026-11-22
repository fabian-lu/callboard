"""Test setup: a separate database `callboard_test` on the dev Postgres (TEST_DATABASE_URL to override)."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import psycopg
import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://callboard:callboard@localhost:5433/callboard_test")
os.environ.update({
    "DATABASE_URL": TEST_URL,
    "PUBLIC_URL": "http://localhost:3000",
    "MAINTAINER_TOKENS": "hermes:test-hermes-token",
    "ADMIN_EMAILS": "Boss@HSBI.de",
    "ALLOWED_EMAIL_DOMAINS": "hsbi.de",
    "ROLL_FORWARD_HOURS": "0",
})
for var in ("SMTP_HOST", "IMPORT_V1_SQLITE", "OPENALEX_API_KEY", "OPENALEX_MAILTO", "S2_API_KEY"):
    os.environ.pop(var, None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _ensure_database() -> None:
    m = re.match(r"postgresql\+psycopg://([^:]+):([^@]+)@([^:/]+):(\d+)/(\w+)", TEST_URL)
    user, pw, host, port, name = m.groups()
    with psycopg.connect(host=host, port=port, user=user, password=pw, dbname="postgres", autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            c.execute(f'CREATE DATABASE "{name}"')


_ensure_database()

from fastapi.testclient import TestClient  # noqa: E402

from app import db, mail, seed  # noqa: E402
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.security import limiter  # noqa: E402

db.init_db()
SEED_VENUES = len(__import__("yaml").safe_load((seed.SEED / "venues.yaml").read_text()))
HERMES = {"Authorization": "Bearer test-hermes-token"}
JSON = {"Content-Type": "application/json"}  # cookie requests without a body still need it (CSRF guard)
PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def fresh_db():
    db.truncate_all()
    seed.load(db.store)
    limiter.reset()
    mail.outbox = []
    settings.import_v1_sqlite = None
    yield
    mail.outbox = None


@pytest.fixture
def client():
    return TestClient(app)


def last_token(kind: str = "verify") -> str:
    for m in reversed(mail.outbox):
        hit = re.search(rf"/{kind}\?token=([A-Za-z0-9_-]+)", m["body"])
        if hit:
            return hit.group(1)
    raise AssertionError(f"no {kind} mail in outbox: {mail.outbox}")


def signup(c: TestClient, email: str = "ada@hsbi.de", name: str = "Ada", password: str = PASSWORD) -> dict:
    """Register + verify (which logs the client in). Returns the User."""
    r = c.post("/api/auth/register", json={"email": email, "password": password, "name": name})
    assert r.status_code == 201, r.text
    r = c.post("/api/auth/verify", json={"token": last_token("verify")})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def user_client(client):
    signup(client)
    return client


@pytest.fixture
def admin_client():
    c = TestClient(app)
    signup(c, email="boss@hsbi.de", name="Boss")
    return c
