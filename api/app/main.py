"""Callboard API v2: publication venues with dates, an .ics feed, accounts, boards, recommendations, agent queue."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from . import auth, db, seed
from .catalog import roll_forward
from .config import settings
from .external import UpstreamError
from .routes_account import router as account_router
from .routes_admin import router as admin_router
from .routes_demo import router as demo_router
from .routes_assist import router as assist_router
from .routes_catalogue import router as catalogue_router
from .routes_llm import router as llm_router
from .routes_projects import router as projects_router
from .routes_user import router as user_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("callboard")
if settings.demo_mode:
    log.warning("DEMO_MODE is on: anyone can start a demo account%s. Only behind another protection (basic auth).",
                f" or sign in as {settings.demo_owner_email}" if settings.demo_owner_email else "")


def startup() -> None:
    db.init_db()
    how = seed.ensure_catalogue()
    if how:
        log.info("empty catalogue filled (%s)", how)


async def _roll_loop(hours: float):
    while True:
        try:
            made = await asyncio.to_thread(roll_forward)
            if made:
                log.info("projected editions: %s", ", ".join(made))
            await asyncio.to_thread(auth.purge_expired)
        except Exception:  # never let the loop die
            log.exception("roll_forward failed")
        await asyncio.sleep(hours * 3600)


@asynccontextmanager
async def lifespan(_app):
    await asyncio.to_thread(startup)
    task = asyncio.create_task(_roll_loop(settings.roll_forward_hours)) if settings.roll_forward_hours > 0 else None
    yield
    if task:
        task.cancel()


DESCRIPTION = """
**Catalogue** (venues, editions, change log, review queue, `/calendar.ics`) is public to read. Writes need an
admin session cookie or `Authorization: Bearer <maintainer token>`; the token's name (or the admin's email local
part) is recorded as the author of every change in the log (`GET /api/changes`).

The server keeps every conference rolling by itself: when a venue's last known deadline passes, it projects the
next edition (same weekday, one year later, marked estimated, author `auto`). The agent only has to confirm.

**Typical maintainer loop**
1. `GET /api/maint/tasks` → research proposed venues / re-check dates users asked about; close with `POST /api/maint/tasks/{id}`.
2. `GET /api/review-queue` → only what is due for a check (estimated info, or not checked for a while), most urgent first.
3. Either `PATCH /api/venues/{id}/editions/{year}` with only what changed (dates merge by `kind`+`label`),
   `PUT` a whole new edition, or `POST .../verify` if nothing changed.
4. Always send `source` (the page you read) and set `status: confirmed` only for officially announced facts.

**Users** (session cookie `cb_session`) have a board, a research profile, a personal calendar feed and
recommendations. State-changing cookie requests must be `Content-Type: application/json` and same-origin.
"""

app = FastAPI(title="Callboard API", version="2.0", description=DESCRIPTION,
              docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan)
app.middleware("http")(auth.csrf_guard)


@app.exception_handler(UpstreamError)
async def upstream_error(_request: Request, exc: UpstreamError):
    return JSONResponse({"detail": exc.message}, status_code=502)


app.include_router(catalogue_router)
app.include_router(assist_router)
app.include_router(account_router)
app.include_router(user_router)
app.include_router(projects_router)
app.include_router(llm_router)
app.include_router(admin_router)
app.include_router(demo_router)


@app.get("/healthz", include_in_schema=False)
def healthz():
    try:
        with db.engine.connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse({"ok": False, "detail": "database unavailable"}, status_code=503)
    return {"ok": True}
