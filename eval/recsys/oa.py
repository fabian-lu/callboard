"""OpenAlex for the evaluation: every response cached on disk (re-runs cost nothing), the key read from the
environment or the repository's .env (never printed), the per-second limit respected, and the spend counted."""
from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import CACHE, ROOT, env_value  # noqa: E402

BASE = "https://api.openalex.org"
DIR = CACHE / "openalex"
DIR.mkdir(parents=True, exist_ok=True)
KEY = env_value("OPENALEX_API_KEY", ROOT / ".env")
SPENT = {"requests": 0, "cached": 0, "usd": 0.0}
_sem = asyncio.Semaphore(8)
_last: list[float] = []


class BudgetExhausted(RuntimeError):
    pass


def _key(path: str, params: dict) -> str:
    return hashlib.sha256((path + "?" + urlencode(sorted(params.items()))).encode()).hexdigest()[:40]


async def get(path: str, params: dict | None = None) -> dict:
    params = {k: v for k, v in (params or {}).items() if v is not None}
    f = DIR / (_key(path, params) + ".json")
    if f.exists():
        SPENT["cached"] += 1
        return json.loads(f.read_text())
    full = dict(params)
    if KEY:
        full["api_key"] = KEY
    async with _sem:
        for attempt in range(6):
            # at most ~20 requests per second (the limit with a key is 30)
            now = time.monotonic()
            _last[:] = [t for t in _last if now - t < 1.0]
            if len(_last) >= 20:
                await asyncio.sleep(1.0 - (now - _last[0]))
            _last.append(time.monotonic())
            async with httpx.AsyncClient(timeout=60, headers={"User-Agent": "Callboard-eval/1.0"}) as c:
                try:
                    r = await c.get(BASE + path, params=full)
                except httpx.HTTPError:
                    await asyncio.sleep(2 + 2 * attempt)
                    continue
            if r.status_code == 429:
                reason = ""
                try:
                    reason = r.json().get("reason", "") or r.json().get("message", "")
                except ValueError:
                    pass
                if "budget" in reason.lower():
                    raise BudgetExhausted("OpenAlex daily budget used up (resets at midnight UTC)")
                await asyncio.sleep(float(r.headers.get("retry-after", 1)) + attempt)
                continue
            if r.status_code >= 500:
                await asyncio.sleep(2 + 2 * attempt)
                continue
            r.raise_for_status()
            data = r.json()
            SPENT["requests"] += 1
            try:
                SPENT["usd"] += float(r.headers.get("x-ratelimit-cost-usd") or 0)
            except ValueError:
                pass
            f.write_text(json.dumps(data))
            return data
    raise RuntimeError(f"OpenAlex {path} failed after retries")


def run(coro):
    return asyncio.run(coro)
