"""Per-user and Hermes LLM configuration + OpenAI-compatible streaming proxy.

Users can either pick one of the deployment's `.env` models (`mode = "default"`) or supply their own
OpenAI-compatible endpoint, API key and model id (`mode = "custom"` — OpenRouter, OpenAI, Google Gemini,
Ollama Cloud, DeepSeek, Groq, LiteLLM, etc.). Admins can likewise switch Hermes live between `.env` models
and any custom OpenAI-compatible provider without restarting containers.

Security invariants:
- Raw API keys are stored server-side in PostgreSQL only, never returned by GET/PUT endpoints (only `has_key`
  and a 4-character masked suffix), never placed in `Profile` / agent context, and never logged.
- A saved key is only ever sent to the base URL it was saved with, and the deployment's `OLLAMA_API_KEY` only to
  the deployment's Hermes upstream (`HERMES_BASE_URL`). Leaving the key empty keeps the saved key only while the
  base URL stays the same; a new base URL needs its own key (keyless local gateways excepted).
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from . import db
from .auth import require_admin, require_user, writer
from .config import settings
from .security import rate_limit

router = APIRouter(tags=["llm"])

DEFAULT_ENV_MODELS = [
    "kimi-k3",
    "kimi-k3.1-pro",
    "glm-5.3",
    "deepseek-v4-pro:0813",
    "mistral-large-4",
    "minimax-m3.1-flash",
    "deepseek-v4.1-flash",
    "gpt-oss:120b",
]

PRESETS = [
    {"id": "openrouter", "label": "OpenRouter", "base_url": "https://openrouter.ai/api/v1",
     "example_model": "anthropic/claude-sonnet-4.5"},
    {"id": "openai", "label": "OpenAI", "base_url": "https://api.openai.com/v1",
     "example_model": "gpt-4.1"},
    {"id": "gemini", "label": "Google Gemini (OpenAI-compatible)",
     "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "example_model": "gemini-2.5-pro"},
    {"id": "ollama", "label": "Ollama Cloud", "base_url": "https://ollama.com/v1",
     "example_model": "kimi-k3"},
    {"id": "deepseek", "label": "DeepSeek", "base_url": "https://api.deepseek.com/v1",
     "example_model": "deepseek-chat"},
    {"id": "groq", "label": "Groq", "base_url": "https://api.groq.com/openai/v1",
     "example_model": "llama-3.3-70b-versatile"},
    {"id": "custom", "label": "Custom OpenAI-compatible / LiteLLM", "base_url": "",
     "example_model": "my-model"},
]


class LlmConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: str = Field(pattern=r"^(default|custom)$")
    provider_label: str | None = Field(None, max_length=60)
    base_url: str | None = Field(None, max_length=400)
    api_key: str | None = Field(None, max_length=600)
    clear_key: bool = False
    model: str | None = Field(None, max_length=160)


class LlmProbeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_url: str | None = Field(None, max_length=400)
    api_key: str | None = Field(None, max_length=600)


def _mask_key(key: str | None) -> str | None:
    if not key:
        return None
    k = key.strip()
    if len(k) <= 6:
        return "••••••"
    return f"••••••{k[-4:]}"


def normalise_base_url(raw: str | None) -> str:
    if not raw or not raw.strip():
        raise HTTPException(400, "Please provide an OpenAI-compatible API base URL (e.g. https://openrouter.ai/api/v1).")
    s = raw.strip().rstrip("/")
    s = re.sub(r"/chat/completions$", "", s, flags=re.I)
    s = re.sub(r"/models$", "", s, flags=re.I)
    parts = urlsplit(s)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise HTTPException(400, "Base URL must start with https:// (or http:// for a local LiteLLM/Ollama gateway).")
    host = parts.hostname.lower()
    if host in ("169.254.169.254", "metadata.google.internal", "db", "postgres", "mailpit") or parts.port == 5432:
        raise HTTPException(400, "That internal host is not allowed as an LLM endpoint.")
    return s


def same_endpoint(a: str | None, b: str | None) -> bool:
    """Whether two base URLs name the same API endpoint.

    Parameters
    ----------
    a, b : str or None
        Base URLs as entered or stored (``/chat/completions`` or ``/models`` suffixes and trailing slashes are
        ignored, as in `normalise_base_url`).

    Returns
    -------
    bool
        True if scheme, host, port and path agree (scheme and host case-insensitively); False if either is
        missing or not a usable base URL.
    """
    if not a or not b:
        return False
    try:
        pa, pb = urlsplit(normalise_base_url(a)), urlsplit(normalise_base_url(b))
    except HTTPException:
        return False
    return ((pa.scheme.lower(), (pa.hostname or "").lower(), pa.port, pa.path, pa.query)
            == (pb.scheme.lower(), (pb.hostname or "").lower(), pb.port, pb.path, pb.query))


def saved_key_for(base_url: str | None, *saved: tuple[str | None, str | None]) -> str | None:
    """The first saved API key that belongs to `base_url`.

    Parameters
    ----------
    base_url : str or None
        The endpoint a request is about to be sent to.
    *saved : tuple of (str or None, str or None)
        ``(base_url, api_key)`` pairs, in order of preference (e.g. the stored settings, then the deployment's).

    Returns
    -------
    str or None
        A key saved for this very endpoint, or None. Keys are never handed to a different endpoint.
    """
    for saved_url, key in saved:
        if key and same_endpoint(saved_url, base_url):
            return key
    return None


def _env_model_list() -> list[str]:
    base = settings.assistant_models or DEFAULT_ENV_MODELS
    out = [settings.assistant_model]
    for m in base:
        if m not in out:
            out.append(m)
    return out


# ---------------------------------------------------------------- storage helpers

def get_user_llm_row(user_id: str) -> dict | None:
    with db.engine.connect() as c:
        r = c.execute(select(db.user_llm_settings).where(db.user_llm_settings.c.user_id == user_id)).first()
    return dict(r._mapping) if r else None


def public_user_llm(row: dict | None) -> dict:
    if not row:
        return {
            "mode": "default",
            "provider_label": "ollama",
            "base_url": None,
            "model": None,
            "has_key": False,
            "key_hint": None,
            "presets": PRESETS,
        }
    return {
        "mode": row["mode"],
        "provider_label": row.get("provider_label") or "custom",
        "base_url": row.get("base_url"),
        "model": row.get("model"),
        "has_key": bool(row.get("api_key")),
        "key_hint": _mask_key(row.get("api_key")),
        "presets": PRESETS,
    }


def get_hermes_llm_raw() -> dict:
    with db.engine.connect() as c:
        r = c.execute(select(db.system_settings.c.data).where(db.system_settings.c.key == "hermes_llm")).first()
    return dict(r.data) if r and isinstance(r.data, dict) else {}


def public_hermes_llm() -> dict:
    raw = get_hermes_llm_raw()
    mode = raw.get("mode") if raw.get("mode") in ("default", "custom") else "default"
    active_model = raw.get("model") or settings.hermes_model
    return {
        "mode": mode,
        "provider_label": raw.get("provider_label") or ("ollama" if mode == "default" else "custom"),
        "base_url": raw.get("base_url") if mode == "custom" else settings.hermes_base_url,
        "model": active_model,
        "has_key": bool(raw.get("api_key")),
        "key_hint": _mask_key(raw.get("api_key")),
        "env_default_model": settings.hermes_model,
        "env_models": _env_model_list(),
        "presets": PRESETS,
    }


async def probe_models(base_url: str, api_key: str | None) -> list[str]:
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            r = await client.get(f"{base_url}/models", headers=headers)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Could not connect to {base_url} ({type(e).__name__}).")
    if r.status_code in (401, 403):
        raise HTTPException(400, "The provider rejected that API key (HTTP 401/403).")
    if r.status_code >= 400:
        raise HTTPException(502, f"Provider returned HTTP {r.status_code} on /models.")
    try:
        payload = r.json()
    except ValueError:
        raise HTTPException(502, "Provider did not return JSON on /models.")
    items = payload.get("data") if isinstance(payload, dict) else (payload if isinstance(payload, list) else [])
    ids = []
    for it in items or []:
        mid = it.get("id") if isinstance(it, dict) else (str(it) if isinstance(it, str) else None)
        if mid and mid not in ids:
            ids.append(str(mid))
    return ids[:250]


async def forward_chat_completions(request: Request, base_url: str, api_key: str | None, forced_model: str | None) -> Response:
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON body.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected JSON object.")
    if forced_model:
        body = {**body, "model": forced_model}

    headers = {"Content-Type": "application/json", "Accept": request.headers.get("accept") or "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    target = f"{base_url.rstrip('/')}/chat/completions"
    is_stream = bool(body.get("stream"))

    if not is_stream:
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=15.0), follow_redirects=True) as client:
            r = await client.post(target, content=json.dumps(body).encode("utf-8"), headers=headers)
        return Response(
            content=r.content,
            status_code=r.status_code,
            media_type=r.headers.get("content-type") or "application/json",
        )

    client = httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=15.0), follow_redirects=True)
    req = client.build_request("POST", target, content=json.dumps(body).encode("utf-8"), headers=headers)
    try:
        upstream = await client.send(req, stream=True)
    except httpx.HTTPError as e:
        await client.aclose()
        raise HTTPException(502, f"Could not reach LLM provider ({type(e).__name__}).")

    if upstream.status_code >= 400:
        err_bytes = await upstream.aread()
        status = upstream.status_code
        ct = upstream.headers.get("content-type") or "application/json"
        await upstream.aclose()
        await client.aclose()
        return Response(content=err_bytes, status_code=status, media_type=ct)

    async def _gen():
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        _gen(),
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type") or "text/event-stream",
    )


# ---------------------------------------------------------------- per-user endpoints

@router.get("/api/me/llm", summary="The signed-in user's LLM provider settings (API key masked)")
def get_my_llm(user: dict = Depends(require_user)):
    return public_user_llm(get_user_llm_row(user["id"]))


@router.put("/api/me/llm", summary="Switch between deployment models and a custom OpenAI-compatible API")
def put_my_llm(body: LlmConfigIn, user: dict = Depends(require_user)):
    prev = get_user_llm_row(user["id"]) or {}
    base_url = prev.get("base_url")
    model = (body.model or "").strip() or prev.get("model")
    if body.mode == "custom":
        base_url = normalise_base_url(body.base_url or prev.get("base_url"))
    elif body.base_url:
        base_url = normalise_base_url(body.base_url)
    # an empty key field keeps the saved key, but only for the endpoint it was saved for
    key = None if body.clear_key else ((body.api_key or "").strip()
                                       or saved_key_for(base_url, (prev.get("base_url"), prev.get("api_key"))))

    if body.mode == "custom":
        if not model:
            raise HTTPException(400, "Please specify a model ID (e.g. gpt-4.1, anthropic/claude-sonnet-4.5, gemini-2.5-pro).")
        if not key and not base_url.startswith("http://localhost") and not base_url.startswith("http://127.0.0.1"):
            raise HTTPException(400, "Please enter an API key for your custom provider.")

    now = db.utcnow()
    values = {
        "user_id": user["id"],
        "mode": body.mode,
        "provider_label": (body.provider_label or prev.get("provider_label") or "custom").strip()[:60],
        "base_url": base_url,
        "api_key": key,
        "model": model,
        "updated_at": now,
    }
    stmt = pg_insert(db.user_llm_settings).values(**values)
    stmt = stmt.on_conflict_do_update(
        index_elements=[db.user_llm_settings.c.user_id],
        set_={k: getattr(stmt.excluded, k) for k in ("mode", "provider_label", "base_url", "api_key", "model", "updated_at")},
    )
    with db.engine.begin() as c:
        c.execute(stmt)
    return public_user_llm(get_user_llm_row(user["id"]))


@router.post("/api/me/llm/models", summary="Test connection and list available models from the user's custom provider")
async def test_my_llm_models(body: LlmProbeIn, user: dict = Depends(require_user)):
    rate_limit(f"llmprobe:{user['id']}", 30, 3600, "Too many provider checks; wait a bit.")
    prev = get_user_llm_row(user["id"]) or {}
    base_url = normalise_base_url(body.base_url or prev.get("base_url"))
    key = (body.api_key or "").strip() or saved_key_for(base_url, (prev.get("base_url"), prev.get("api_key")))
    models = await probe_models(base_url, key)
    return {"ok": True, "models": models}


@router.get("/api/me/llm-proxy/v1/models", include_in_schema=False)
def my_llm_proxy_models(user: dict = Depends(require_user)):
    row = get_user_llm_row(user["id"]) or {}
    m = row.get("model") or settings.assistant_model
    return {"object": "list", "data": [{"id": m, "object": "model"}]}


@router.post("/api/me/llm-proxy/v1/chat/completions", include_in_schema=False)
async def my_llm_proxy_completions(request: Request, user: dict = Depends(require_user)):
    row = get_user_llm_row(user["id"])
    if not row or row.get("mode") != "custom" or not row.get("base_url") or not row.get("model"):
        raise HTTPException(400, "Custom LLM provider is not configured on this account.")
    return await forward_chat_completions(request, row["base_url"], row.get("api_key"), row["model"])


# ---------------------------------------------------------------- Hermes maintainer LLM config & proxy

@router.get("/api/hermes/llm-status", summary="Public non-sensitive summary of which model Hermes currently runs on")
def hermes_llm_status(user: dict = Depends(require_user)):
    info = public_hermes_llm()
    return {"mode": info["mode"], "provider_label": info["provider_label"], "model": info["model"]}


@router.get("/api/admin/hermes-llm", summary="Read Hermes LLM provider & model configuration (admins only)")
def get_admin_hermes_llm(admin: dict = Depends(require_admin)):
    return public_hermes_llm()


@router.put("/api/admin/hermes-llm", summary="Switch Hermes live between .env models and any custom OpenAI-compatible API")
def put_admin_hermes_llm(body: LlmConfigIn, admin: dict = Depends(require_admin)):
    prev = get_hermes_llm_raw()
    model = (body.model or "").strip() or prev.get("model") or settings.hermes_model
    base_url = prev.get("base_url")
    if body.mode == "custom":
        base_url = normalise_base_url(body.base_url or prev.get("base_url"))
    elif body.base_url:
        base_url = normalise_base_url(body.base_url)
    key = None if body.clear_key else ((body.api_key or "").strip()
                                       or saved_key_for(base_url, (prev.get("base_url"), prev.get("api_key"))))

    if body.mode == "custom":
        if not key and not base_url.startswith("http://localhost") and not base_url.startswith("http://127.0.0.1"):
            raise HTTPException(400, "Please enter an API key for Hermes's custom provider.")

    data = {
        "mode": body.mode,
        "provider_label": (body.provider_label or ("ollama" if body.mode == "default" else "custom")).strip()[:60],
        "base_url": base_url,
        "api_key": key,
        "model": model,
    }
    now = db.utcnow()
    stmt = pg_insert(db.system_settings).values(key="hermes_llm", data=data, updated_at=now)
    stmt = stmt.on_conflict_do_update(
        index_elements=[db.system_settings.c.key],
        set_={"data": stmt.excluded.data, "updated_at": stmt.excluded.updated_at},
    )
    with db.engine.begin() as c:
        c.execute(stmt)
    return public_hermes_llm()


@router.post("/api/admin/hermes-llm/models", summary="Test connection and list models for Hermes's custom provider")
async def test_admin_hermes_models(body: LlmProbeIn, admin: dict = Depends(require_admin)):
    prev = get_hermes_llm_raw()
    base_url = normalise_base_url(body.base_url or prev.get("base_url") or settings.hermes_base_url)
    key = (body.api_key or "").strip() or saved_key_for(base_url, (prev.get("base_url"), prev.get("api_key")),
                                                         (settings.hermes_base_url, settings.ollama_api_key))
    models = await probe_models(base_url, key)
    return {"ok": True, "models": models}


def _resolve_hermes_upstream() -> tuple[str, str | None, str]:
    raw = get_hermes_llm_raw()
    if raw.get("mode") == "custom" and raw.get("base_url"):
        return raw["base_url"], raw.get("api_key"), (raw.get("model") or settings.hermes_model)
    return settings.hermes_base_url, settings.ollama_api_key, (raw.get("model") or settings.hermes_model)


@router.get("/api/maint/llm-proxy/v1/models", include_in_schema=False)
def maint_llm_proxy_models(who: str = Depends(writer)):
    _, _, model = _resolve_hermes_upstream()
    return {"object": "list", "data": [{"id": model, "object": "model"}]}


@router.post("/api/maint/llm-proxy/v1/chat/completions", include_in_schema=False)
async def maint_llm_proxy_completions(request: Request, who: str = Depends(writer)):
    base_url, api_key, model = _resolve_hermes_upstream()
    if not api_key and not base_url.startswith("http://localhost") and not base_url.startswith("http://127.0.0.1"):
        raise HTTPException(503, "No upstream API key configured for Hermes (set OLLAMA_API_KEY or configure a custom key in /admin).")
    return await forward_chat_completions(request, base_url, api_key, model)
