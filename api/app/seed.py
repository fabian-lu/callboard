"""Fill an empty catalogue: from the seed files (as in v1), or from a v1 SQLite database (IMPORT_V1_SQLITE).

    python -m app.seed            # load if empty
    python -m app.seed --reset    # wipe catalogue, change log and boards, then reload (loses agent edits!)
"""
from __future__ import annotations

import argparse
import json
import logging
import sqlite3
from pathlib import Path

import yaml
from pydantic import ValidationError
from sqlalchemy import text

from . import db
from .config import settings
from .models import Edition, Venue

SEED = Path(__file__).resolve().parent.parent / "seed"
log = logging.getLogger("callboard.seed")


def load(store, actor: str = "seed") -> None:
    venues = yaml.safe_load((SEED / "venues.yaml").read_text())
    metrics = yaml.safe_load((SEED / "metrics.yaml").read_text()) or {}
    ids = set()
    for v in venues:
        m = metrics.get(v["id"]) or {}
        for key in ("acceptance", "turnaround", "h5", "h5_source", "openalex_id", "issn"):
            if m.get(key) is not None and v.get(key) is None:
                v[key] = m[key]
        if not v.get("examples") and m.get("examples"):
            v["examples"] = m["examples"]
        v.setdefault("added_by", actor)
        data = Venue.model_validate(v).model_dump(mode="json")
        store.save_venue(data, actor, "create", ["seeded"], log=False)
        ids.add(data["id"])
    editions = yaml.safe_load((SEED / "editions.yaml").read_text()) or []
    for e in editions:
        vid = e.pop("venue")
        if vid not in ids:
            raise SystemExit(f"editions.yaml references unknown venue '{vid}'")
        data = Edition.model_validate(e).model_dump(mode="json")
        store.save_edition(vid, data, actor, "create", ["seeded"], log=False, checked=False)
    store.log(actor, "seed", "*", [f"{len(ids)} venues and {len(editions)} editions loaded from seed files"])


def _open_sqlite(path: str) -> sqlite3.Connection:
    if not Path(path).is_file():
        raise SystemExit(f"IMPORT_V1_SQLITE: no such file: {path}")
    for uri in (f"file:{path}?mode=ro", f"file:{path}?immutable=1"):
        try:
            conn = sqlite3.connect(uri, uri=True)
            conn.execute("SELECT 1 FROM venues LIMIT 1")
            conn.row_factory = sqlite3.Row
            return conn
        except sqlite3.Error:
            continue
    raise SystemExit(f"IMPORT_V1_SQLITE: cannot read {path} as a v1 venues database")


def import_v1_sqlite(path: str) -> dict:
    """Copy venues, editions (with updated_*/checked_*) and the change log from a v1 SQLite file."""
    src = _open_sqlite(path)
    counts = {"venues": 0, "editions": 0, "changes": 0}
    with db.engine.begin() as c:
        ids = set()
        for r in src.execute("SELECT * FROM venues ORDER BY id"):
            raw = json.loads(r["data"])
            raw.setdefault("added_by", "seed")
            try:
                data = Venue.model_validate(raw).model_dump(mode="json")
            except ValidationError as e:  # keep the document; the v1 API validated it on write
                log.warning("v1 venue %s does not validate (%s); imported as is", r["id"], e.error_count())
                data = {"openalex_id": None, "issn": [], "review_status": "curated", **raw}
            c.execute(db.venues.insert().values(id=r["id"], data=data, updated_at=db.parse_ts(r["updated_at"]),
                                                updated_by=r["updated_by"]))
            ids.add(r["id"])
            counts["venues"] += 1
        for r in src.execute("SELECT * FROM editions ORDER BY venue_id, year"):
            if r["venue_id"] not in ids:
                log.warning("skipping orphan v1 edition %s/%s", r["venue_id"], r["year"])
                continue
            c.execute(db.editions.insert().values(
                venue_id=r["venue_id"], year=r["year"], data=json.loads(r["data"]),
                updated_at=db.parse_ts(r["updated_at"]), updated_by=r["updated_by"],
                checked_at=db.parse_ts(r["checked_at"]), checked_by=r["checked_by"]))
            counts["editions"] += 1
        for r in src.execute("SELECT * FROM changes ORDER BY id"):
            c.execute(db.changes.insert().values(id=r["id"], ts=db.parse_ts(r["ts"]), actor=r["actor"], action=r["action"],
                                                 target=r["target"], lines=json.loads(r["lines"]),
                                                 source=r["source"], reason=r["reason"]))
            counts["changes"] += 1
        c.execute(text("SELECT setval(pg_get_serial_sequence('changes', 'id'), COALESCE((SELECT MAX(id) FROM changes), 0) + 1, false)"))
        db.Store._log(c, "import", "import", "*", [
            f"{counts['venues']} venues, {counts['editions']} editions and {counts['changes']} changes imported from v1"])
    src.close()
    return counts


def ensure_catalogue() -> str | None:
    """On an empty catalogue: import v1 (IMPORT_V1_SQLITE) or load the seed files. Safe with several workers."""
    with db.engine.begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(724002)"))
        if c.execute(text("SELECT EXISTS (SELECT 1 FROM venues)")).scalar():
            return None
        if settings.import_v1_sqlite:
            counts = import_v1_sqlite(settings.import_v1_sqlite)
            log.info("imported v1 database %s: %s", settings.import_v1_sqlite, counts)
            return "import"
        load(db.store)
        log.info("catalogue seeded from %s", SEED)
        return "seed"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()
    db.init_db()
    if args.reset:
        with db.engine.begin() as conn:
            conn.execute(text("TRUNCATE editions, venues, changes RESTART IDENTITY CASCADE"))
    print(ensure_catalogue() or "catalogue not empty; use --reset to reload")
