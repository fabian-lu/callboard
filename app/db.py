"""SQLite storage. Venues and editions are JSON documents; every write lands in the change log."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS venues (
    id TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS editions (
    venue_id TEXT NOT NULL, year INTEGER NOT NULL, data TEXT NOT NULL,
    updated_at TEXT NOT NULL, updated_by TEXT NOT NULL, checked_at TEXT, checked_by TEXT,
    PRIMARY KEY (venue_id, year));
CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    target TEXT NOT NULL, lines TEXT NOT NULL, source TEXT, reason TEXT);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class Store:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock, self.conn:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.executescript(SCHEMA)

    # ------------------------------------------------------------ reads
    def is_empty(self) -> bool:
        return self.conn.execute("SELECT COUNT(*) FROM venues").fetchone()[0] == 0

    def venues(self) -> list[dict]:
        with self.lock:
            return [json.loads(r["data"]) for r in self.conn.execute("SELECT data FROM venues ORDER BY id")]

    def venue(self, vid: str) -> dict | None:
        with self.lock:
            r = self.conn.execute("SELECT data FROM venues WHERE id=?", (vid,)).fetchone()
        return json.loads(r["data"]) if r else None

    def _edition_row(self, r) -> dict:
        return {**json.loads(r["data"]), "year": r["year"], "updated_at": r["updated_at"], "updated_by": r["updated_by"],
                "checked_at": r["checked_at"], "checked_by": r["checked_by"]}

    def editions(self, vid: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM editions", ()
        if vid:
            q, args = q + " WHERE venue_id=?", (vid,)
        with self.lock:
            return [{**self._edition_row(r), "venue": r["venue_id"]} for r in self.conn.execute(q + " ORDER BY year", args)]

    def edition(self, vid: str, year: int) -> dict | None:
        """Stored data only (no meta), as used for diffs and merges."""
        with self.lock:
            r = self.conn.execute("SELECT data FROM editions WHERE venue_id=? AND year=?", (vid, year)).fetchone()
        return json.loads(r["data"]) if r else None

    def changes(self, limit: int = 100, before: int | None = None) -> list[dict]:
        q, args = "SELECT * FROM changes", []
        if before:
            q, args = q + " WHERE id < ?", [before]
        with self.lock:
            rows = self.conn.execute(q + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
        return [{**dict(r), "lines": json.loads(r["lines"])} for r in rows]

    # ------------------------------------------------------------ writes
    def _log(self, actor, action, target, lines, source=None, reason=None):
        self.conn.execute(
            "INSERT INTO changes (ts, actor, action, target, lines, source, reason) VALUES (?,?,?,?,?,?,?)",
            (now_iso(), actor, action, target, json.dumps(lines, ensure_ascii=False), source, reason))

    def log(self, actor, action, target, lines, source=None, reason=None):
        with self.lock, self.conn:
            self._log(actor, action, target, lines, source, reason)

    def save_venue(self, data: dict, actor: str, action: str, lines: list[str], reason=None, log=True):
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO venues (id, data, updated_at, updated_by) VALUES (?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at, updated_by=excluded.updated_by",
                (data["id"], json.dumps(data, ensure_ascii=False), now_iso(), actor))
            if log:
                self._log(actor, action, data["id"], lines, None, reason)

    def delete_venue(self, vid: str, actor: str, reason=None):
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM editions WHERE venue_id=?", (vid,))
            self.conn.execute("DELETE FROM venues WHERE id=?", (vid,))
            self._log(actor, "delete", vid, ["venue and its editions deleted"], None, reason)

    def save_edition(self, vid: str, data: dict, actor: str, action: str, lines: list[str],
                     source=None, reason=None, log=True, checked=True):
        ts = now_iso()
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO editions (venue_id, year, data, updated_at, updated_by, checked_at, checked_by) VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(venue_id, year) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at, "
                "updated_by=excluded.updated_by, checked_at=COALESCE(excluded.checked_at, editions.checked_at), "
                "checked_by=COALESCE(excluded.checked_by, editions.checked_by)",
                (vid, data["year"], json.dumps(data, ensure_ascii=False), ts, actor,
                 ts if checked else None, actor if checked else None))
            if log:
                self._log(actor, action, f"{vid}/{data['year']}", lines, source, reason)

    def mark_checked(self, vid: str, year: int, actor: str, source=None, reason=None):
        with self.lock, self.conn:
            self.conn.execute("UPDATE editions SET checked_at=?, checked_by=? WHERE venue_id=? AND year=?",
                              (now_iso(), actor, vid, year))
            self._log(actor, "verified", f"{vid}/{year}", ["checked, no changes"], source, reason)

    def delete_edition(self, vid: str, year: int, actor: str, reason=None):
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM editions WHERE venue_id=? AND year=?", (vid, year))
            self._log(actor, "delete", f"{vid}/{year}", ["edition deleted"], None, reason)
