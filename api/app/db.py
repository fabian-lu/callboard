"""PostgreSQL storage (SQLAlchemy Core + psycopg 3).

Venues and editions are JSONB documents like in v1; every catalogue write lands in the change log.
`Store` keeps the v1 method names so the catalogue logic did not have to change.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from sqlalchemy import (BigInteger, Column, DateTime, ForeignKey, Identity, Index, Integer, MetaData, SmallInteger,
                        Table, Text, create_engine, delete, func, select, text, update)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

from .config import settings

log = logging.getLogger("callboard.db")
TS = DateTime(timezone=True)
metadata = MetaData()

# ---------------------------------------------------------------- tables

users = Table(
    "users", metadata,
    Column("id", Text, primary_key=True),
    Column("email", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False, server_default="user"),
    Column("verified_at", TS),
    Column("created_at", TS, nullable=False),
    Column("last_login_at", TS),
    Column("calendar_token", Text, nullable=False, unique=True),
    Column("check_days", SmallInteger, nullable=False, server_default="3"),  # update interval for followed venues: 1|3|7
)

sessions = Table(
    "sessions", metadata,
    Column("id", Text, primary_key=True),  # sha256 of the cookie value; the raw id never touches the DB
    Column("user_id", Text, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("created_at", TS, nullable=False),
    Column("expires_at", TS, nullable=False),
    Column("user_agent", Text),
    Column("ip", Text),
)

email_tokens = Table(
    "email_tokens", metadata,
    Column("token_hash", Text, primary_key=True),
    Column("user_id", Text, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("purpose", Text, nullable=False),  # verify | reset
    Column("created_at", TS, nullable=False),
    Column("expires_at", TS, nullable=False),
    Column("used_at", TS),
)

venues = Table(
    "venues", metadata,
    Column("id", Text, primary_key=True),
    Column("data", JSONB, nullable=False),
    Column("updated_at", TS, nullable=False),
    Column("updated_by", Text, nullable=False),
)

editions = Table(
    "editions", metadata,
    Column("venue_id", Text, ForeignKey("venues.id", ondelete="CASCADE"), primary_key=True),
    Column("year", Integer, primary_key=True),
    Column("data", JSONB, nullable=False),
    Column("updated_at", TS, nullable=False),
    Column("updated_by", Text, nullable=False),
    Column("checked_at", TS),
    Column("checked_by", Text),
)

changes = Table(
    "changes", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("ts", TS, nullable=False),
    Column("actor", Text, nullable=False),
    Column("action", Text, nullable=False),
    Column("target", Text, nullable=False),
    Column("lines", JSONB, nullable=False),
    Column("source", Text),
    Column("reason", Text),
)

board_items = Table(
    "board_items", metadata,
    Column("user_id", Text, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("venue_id", Text, ForeignKey("venues.id", ondelete="CASCADE"), primary_key=True),
    Column("status", Text, nullable=False),  # following | hidden
    Column("priority", SmallInteger),
    Column("note", Text),
    Column("added_by", Text, nullable=False, server_default="user"),  # user | assistant
    Column("created_at", TS, nullable=False),
    Column("updated_at", TS, nullable=False),
    Index("ix_board_items_venue", "venue_id"),
)

profiles = Table(
    "profiles", metadata,
    Column("user_id", Text, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("data", JSONB, nullable=False),
    Column("updated_at", TS, nullable=False),
)

tasks = Table(
    "tasks", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("kind", Text, nullable=False),  # research_venue | check_dates
    Column("venue_id", Text),
    Column("payload", JSONB, nullable=False),
    Column("status", Text, nullable=False, server_default="open"),  # open | done | failed
    Column("result", Text),
    Column("created_by", Text, ForeignKey("users.id", ondelete="SET NULL"), index=True),
    Column("created_at", TS, nullable=False),
    Column("updated_at", TS, nullable=False),
    Index("ix_tasks_status", "status", "id"),
)

openalex_cache = Table(
    "openalex_cache", metadata,
    Column("key", Text, primary_key=True),
    Column("body", JSONB, nullable=False),
    Column("fetched_at", TS, nullable=False),
)

projects = Table(
    "projects", metadata,
    Column("id", Text, primary_key=True),
    Column("user_id", Text, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("data", JSONB, nullable=False),
    Column("created_at", TS, nullable=False),
    Column("updated_at", TS, nullable=False),
)

user_llm_settings = Table(
    "user_llm_settings", metadata,
    Column("user_id", Text, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("mode", Text, nullable=False, server_default="default"),  # default | custom
    Column("provider_label", Text),
    Column("base_url", Text),
    Column("api_key", Text),
    Column("model", Text),
    Column("updated_at", TS, nullable=False),
)

system_settings = Table(
    "system_settings", metadata,
    Column("key", Text, primary_key=True),
    Column("data", JSONB, nullable=False),
    Column("updated_at", TS, nullable=False),
)

ALL_TABLES = [system_settings, user_llm_settings, projects, openalex_cache, tasks, profiles, board_items, changes, editions, venues, email_tokens, sessions, users]

# ---------------------------------------------------------------- engine & helpers

engine: Engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=5, max_overflow=10)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def z(dt: datetime | None) -> str | None:
    """Timestamp -> ISO-8601 UTC with Z (second precision), as in v1."""
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


ADDED_COLUMNS = [
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS check_days SMALLINT NOT NULL DEFAULT 3",
]


def init_db(retries: int = 30, delay: float = 2.0) -> None:
    """Create tables (no migrations yet). Waits for the database to come up (docker compose start order)."""
    for attempt in range(1, retries + 1):
        try:
            with engine.begin() as conn:
                conn.execute(text("SELECT pg_advisory_xact_lock(724001)"))  # several workers starting at once
                metadata.create_all(conn)
                for stmt in ADDED_COLUMNS:  # create_all makes missing tables only; columns added later go here
                    conn.execute(text(stmt))
            return
        except Exception as e:  # OperationalError while Postgres is starting
            if attempt == retries:
                raise
            log.warning("database not ready (%s); retrying in %.0fs", type(e).__name__, delay)
            time.sleep(delay)


def truncate_all() -> None:
    """Tests only: wipe every table."""
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE " + ", ".join(t.name for t in ALL_TABLES) + " RESTART IDENTITY CASCADE"))


# ---------------------------------------------------------------- catalogue store (v1 API)

class Store:
    def __init__(self, eng: Engine):
        self.engine = eng

    # ------------------------------------------------------------ reads
    def is_empty(self) -> bool:
        with self.engine.connect() as c:
            return c.execute(select(func.count()).select_from(venues)).scalar_one() == 0

    def venues(self) -> list[dict]:
        with self.engine.connect() as c:
            return [r.data for r in c.execute(select(venues.c.data).order_by(venues.c.id))]

    def venue(self, vid: str) -> dict | None:
        with self.engine.connect() as c:
            return c.execute(select(venues.c.data).where(venues.c.id == vid)).scalar_one_or_none()

    @staticmethod
    def _edition_row(r) -> dict:
        return {**r.data, "year": r.year, "updated_at": z(r.updated_at), "updated_by": r.updated_by,
                "checked_at": z(r.checked_at), "checked_by": r.checked_by}

    def editions(self, vid: str | None = None) -> list[dict]:
        q = select(editions)
        if vid:
            q = q.where(editions.c.venue_id == vid)
        with self.engine.connect() as c:
            return [{**self._edition_row(r), "venue": r.venue_id} for r in c.execute(q.order_by(editions.c.year))]

    def edition(self, vid: str, year: int) -> dict | None:
        """Stored data only (no meta), as used for diffs and merges."""
        with self.engine.connect() as c:
            return c.execute(select(editions.c.data).where(editions.c.venue_id == vid, editions.c.year == year)).scalar_one_or_none()

    def changes(self, limit: int = 100, before: int | None = None) -> list[dict]:
        q = select(changes)
        if before:
            q = q.where(changes.c.id < before)
        with self.engine.connect() as c:
            rows = c.execute(q.order_by(changes.c.id.desc()).limit(limit)).all()
        return [{"id": r.id, "ts": z(r.ts), "actor": r.actor, "action": r.action, "target": r.target,
                 "lines": r.lines, "source": r.source, "reason": r.reason} for r in rows]

    # ------------------------------------------------------------ writes
    @staticmethod
    def _log(conn, actor, action, target, lines, source=None, reason=None):
        conn.execute(changes.insert().values(ts=utcnow(), actor=actor, action=action, target=target,
                                             lines=list(lines), source=source, reason=reason))

    def log(self, actor, action, target, lines, source=None, reason=None):
        with self.engine.begin() as c:
            self._log(c, actor, action, target, lines, source, reason)

    def save_venue(self, data: dict, actor: str, action: str, lines: list[str], reason=None, log=True):
        stmt = pg_insert(venues).values(id=data["id"], data=data, updated_at=utcnow(), updated_by=actor)
        stmt = stmt.on_conflict_do_update(index_elements=[venues.c.id], set_={
            "data": stmt.excluded.data, "updated_at": stmt.excluded.updated_at, "updated_by": stmt.excluded.updated_by})
        with self.engine.begin() as c:
            c.execute(stmt)
            if log:
                self._log(c, actor, action, data["id"], lines, None, reason)

    def insert_venue(self, data: dict, actor: str, lines: list[str], reason=None):
        """Create only; raises IntegrityError when the id is taken."""
        with self.engine.begin() as c:
            c.execute(venues.insert().values(id=data["id"], data=data, updated_at=utcnow(), updated_by=actor))
            self._log(c, actor, "create", data["id"], lines, None, reason)

    def delete_venue(self, vid: str, actor: str, reason=None):
        with self.engine.begin() as c:
            c.execute(delete(editions).where(editions.c.venue_id == vid))
            c.execute(delete(venues).where(venues.c.id == vid))
            self._log(c, actor, "delete", vid, ["venue and its editions deleted"], None, reason)

    def save_edition(self, vid: str, data: dict, actor: str, action: str, lines: list[str],
                     source=None, reason=None, log=True, checked=True):
        ts = utcnow()
        stmt = pg_insert(editions).values(venue_id=vid, year=data["year"], data=data, updated_at=ts, updated_by=actor,
                                          checked_at=ts if checked else None, checked_by=actor if checked else None)
        stmt = stmt.on_conflict_do_update(index_elements=[editions.c.venue_id, editions.c.year], set_={
            "data": stmt.excluded.data, "updated_at": stmt.excluded.updated_at, "updated_by": stmt.excluded.updated_by,
            "checked_at": func.coalesce(stmt.excluded.checked_at, editions.c.checked_at),
            "checked_by": func.coalesce(stmt.excluded.checked_by, editions.c.checked_by)})
        with self.engine.begin() as c:
            c.execute(stmt)
            if log:
                self._log(c, actor, action, f"{vid}/{data['year']}", lines, source, reason)

    def mark_checked(self, vid: str, year: int, actor: str, source=None, reason=None):
        with self.engine.begin() as c:
            c.execute(update(editions).where(editions.c.venue_id == vid, editions.c.year == year)
                      .values(checked_at=utcnow(), checked_by=actor))
            self._log(c, actor, "verified", f"{vid}/{year}", ["checked, no changes"], source, reason)

    def delete_edition(self, vid: str, year: int, actor: str, reason=None):
        with self.engine.begin() as c:
            c.execute(delete(editions).where(editions.c.venue_id == vid, editions.c.year == year))
            self._log(c, actor, "delete", f"{vid}/{year}", ["edition deleted"], None, reason)


store = Store(engine)
