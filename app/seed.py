"""Load the seed data into an empty database.

    python -m app.seed            # load if empty
    python -m app.seed --reset    # wipe the database and reload (loses agent edits!)
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import yaml

from .models import Edition, Venue

SEED = Path(__file__).resolve().parent.parent / "seed"


def load(store, actor: str = "seed") -> None:
    venues = yaml.safe_load((SEED / "venues.yaml").read_text())
    metrics = yaml.safe_load((SEED / "metrics.yaml").read_text()) or {}
    ids = set()
    for v in venues:
        m = metrics.get(v["id"]) or {}
        for key in ("acceptance", "h5", "h5_source"):
            if m.get(key) is not None and v.get(key) is None:
                v[key] = m[key]
        if not v.get("examples") and m.get("examples"):
            v["examples"] = m["examples"]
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


if __name__ == "__main__":
    from .db import Store

    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()
    path = os.environ.get("VENUES_DB", str(SEED.parent / "data" / "venues.db"))
    if args.reset:
        for suffix in ("", "-wal", "-shm"):
            Path(path + suffix).unlink(missing_ok=True)
    s = Store(path)
    if s.is_empty():
        load(s)
        print("seeded", path)
    else:
        print("database not empty; use --reset to reload")
