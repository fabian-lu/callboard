"""OpenAlex and Semantic Scholar clients. OpenAlex responses are cached in Postgres for 24 h.

Upstream trouble (timeouts, rate limits, 5xx, garbage) becomes `UpstreamError` -> HTTP 502 with a clear message.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from . import db
from .config import settings

log = logging.getLogger("callboard.external")
OPENALEX = "https://api.openalex.org"
S2 = "https://api.semanticscholar.org/graph/v1"
TIMEOUT = httpx.Timeout(15.0, connect=10.0)
CACHE_TTL = timedelta(hours=24)
USER_AGENT = "Callboard/2.0 (venue tracker)"


class UpstreamError(Exception):
    """Shown to the client as 502 {"detail": message}."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class UpstreamNotFound(Exception):
    pass


SHAPE_ERRORS = (KeyError, TypeError, AttributeError, IndexError)


def malformed(service: str, exc: Exception) -> UpstreamError:
    """For responses that parse as JSON but not in the expected shape (never a 500)."""
    log.warning("unexpected %s response shape: %r", service, exc)
    return UpstreamError(f"{service} sent data in an unexpected format. Please try again later.")


RETRY_WAITS = (1.5, 4.0)  # seconds before the second and third try after a 429


def _retry_after(r: httpx.Response, default: float) -> float:
    try:
        return min(max(float(r.headers.get("retry-after", default)), 0.5), 10.0)
    except ValueError:
        return default


async def _get(service: str, url: str, params: dict, headers: dict | None = None) -> dict:
    for attempt in range(len(RETRY_WAITS) + 1):
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as c:
                r = await c.get(url, params=params, headers=headers or {})
        except httpx.TimeoutException:
            raise UpstreamError(f"{service} did not answer in time. Please try again in a minute.")
        except httpx.HTTPError as e:
            raise UpstreamError(f"Could not reach {service} ({type(e).__name__}). Please try again later.")
        if r.status_code != 429 or attempt == len(RETRY_WAITS):
            break
        # short bursts (several searches at once) hit the per-second limit: wait and try again
        await asyncio.sleep(_retry_after(r, RETRY_WAITS[attempt]))
    if r.status_code == 404:
        raise UpstreamNotFound(service)
    if r.status_code == 429:
        raise UpstreamError(f"{service} rate limit reached. Please try again in a few minutes.")
    if r.status_code >= 400:
        log.warning("%s %s -> HTTP %s: %s", service, url, r.status_code, r.text[:300])
        raise UpstreamError(f"{service} returned an error (HTTP {r.status_code}). Please try again later.")
    try:
        data = r.json()
    except ValueError:
        raise UpstreamError(f"{service} sent an unreadable response. Please try again later.")
    if not isinstance(data, dict):
        raise UpstreamError(f"{service} sent an unexpected response.")
    return data


# ---------------------------------------------------------------- cache

def _cache_get(key: str) -> dict | None:
    with db.engine.connect() as c:
        r = c.execute(select(db.openalex_cache.c.body).where(
            db.openalex_cache.c.key == key, db.openalex_cache.c.fetched_at > db.utcnow() - CACHE_TTL)).first()
    return r.body if r else None


def _cache_put(key: str, body: dict) -> None:
    stmt = pg_insert(db.openalex_cache).values(key=key, body=body, fetched_at=db.utcnow())
    stmt = stmt.on_conflict_do_update(index_elements=[db.openalex_cache.c.key],
                                      set_={"body": stmt.excluded.body, "fetched_at": stmt.excluded.fetched_at})
    with db.engine.begin() as c:
        c.execute(stmt)


async def openalex(path: str, params: dict | None = None) -> dict:
    params = {k: v for k, v in (params or {}).items() if v is not None}
    key = path + "?" + urlencode(sorted(params.items()))
    cached = await asyncio.to_thread(_cache_get, key)
    if cached is not None:
        return cached
    full = dict(params)
    if settings.openalex_mailto:
        full["mailto"] = settings.openalex_mailto
    if settings.openalex_api_key:
        full["api_key"] = settings.openalex_api_key
    data = await _get("OpenAlex", OPENALEX + path, full)
    try:
        await asyncio.to_thread(_cache_put, key, data)
    except Exception:  # caching is best effort
        log.exception("could not cache OpenAlex response")
    return data


async def s2(path: str, params: dict | None = None) -> dict:
    headers = {"x-api-key": settings.s2_api_key} if settings.s2_api_key else {}
    return await _get("Semantic Scholar", S2 + path, params or {}, headers)


def short_id(oid: str | None) -> str | None:
    """'https://openalex.org/S123' -> 'S123'."""
    return oid.rstrip("/").rsplit("/", 1)[-1] if oid else None
