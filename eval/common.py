"""Shared helpers for the evaluation scripts: paths, the production code on sys.path, bootstrap intervals."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
API = ROOT / "api"
SEED = API / "seed"
CACHE = EVAL / "cache"
RESULTS = EVAL / "results"
CACHE.mkdir(exist_ok=True)
RESULTS.mkdir(exist_ok=True)

# The production code is imported, not copied, so the evaluation measures what runs in Callboard.
sys.path.insert(0, str(API))


def commit() -> str:
    try:
        sha = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "api"], capture_output=True,
                               text=True).stdout.strip()
        return sha + ("+dirty-api" if dirty else "")
    except Exception:
        return "unknown"


def stamp() -> dict:
    return {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "commit": commit()}


def save(name: str, data: dict) -> Path:
    path = RESULTS / name
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n")
    return path


def bootstrap(units: list, stat, reps: int = 2000, seed: int = 7, alpha: float = 0.05) -> tuple[float, float]:
    """Percentile interval of `stat(sample)` when whole units (e.g. venues) are resampled with replacement."""
    if not units:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    n = len(units)
    vals = []
    for _ in range(reps):
        idx = rng.integers(0, n, n)
        v = stat([units[i] for i in idx])
        if v is not None and not (isinstance(v, float) and np.isnan(v)):
            vals.append(v)
    if not vals:
        return (float("nan"), float("nan"))
    lo, hi = np.percentile(vals, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return (float(lo), float(hi))


def env_value(name: str, env_file: Path | None = None) -> str | None:
    """A variable from the environment, else from an env file (never printed)."""
    if os.environ.get(name):
        return os.environ[name]
    if env_file and env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None
