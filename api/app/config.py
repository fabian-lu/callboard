"""Settings, read once from the environment. Tests may change attributes of `settings` at runtime."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit


def _bool(v: str | None, default: bool = False) -> bool:
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _list(v: str | None) -> list[str]:
    return [x.strip() for x in (v or "").split(",") if x.strip()]


def parse_tokens(raw: str) -> dict[str, str]:
    """"hermes:<token>,other:<token>" -> {token: name}."""
    out = {}
    for part in raw.split(","):
        if ":" in part:
            name, tok = part.split(":", 1)
            if tok.strip() and name.strip():
                out[tok.strip()] = name.strip()
    return out


@dataclass
class Settings:
    database_url: str = "postgresql+psycopg://callboard:callboard@localhost:5433/callboard"
    public_url: str = "http://localhost:3000"
    allowed_email_domains: list[str] = field(default_factory=lambda: ["hsbi.de"])
    registration_open: bool = True  # REGISTRATION_OPEN=false: no new accounts (existing ones can sign in)
    # Showcase mode, only for a site protected otherwise (basic auth in front), never public:
    # signed-out visitors get a start page with "Start a demo" (a temporary account, deleted after
    # demo_hours) and, if demo_owner_email is set, "Continue as <owner>" (no password).
    demo_mode: bool = False
    demo_owner_email: str | None = None
    demo_hours: int = 24
    admin_emails: set[str] = field(default_factory=set)
    maintainer_tokens: dict[str, str] = field(default_factory=dict)  # token -> name
    session_days: int = 30
    cookie_secure: bool = False
    smtp_host: str | None = None
    smtp_port: int = 1025
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "Callboard <no-reply@callboard.local>"
    smtp_starttls: bool = False
    openalex_mailto: str | None = None
    openalex_api_key: str | None = None
    s2_api_key: str | None = None
    ollama_api_key: str | None = None
    ollama_base_url: str = "https://ollama.com/v1"
    assistant_model: str = "kimi-k3"
    assistant_models: list[str] = field(default_factory=list)
    hermes_model: str = "kimi-k3"
    hermes_base_url: str = "https://ollama.com/v1"
    import_v1_sqlite: str | None = None
    roll_forward_hours: float = 6.0

    @property
    def public_origin(self) -> str:
        p = urlsplit(self.public_url)
        return f"{p.scheme}://{p.netloc}".lower()

    @property
    def public_base(self) -> str:
        return self.public_url.rstrip("/")

    @property
    def public_host(self) -> str:
        return urlsplit(self.public_url).hostname or "callboard"

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        public_url = env.get("PUBLIC_URL", "").strip() or "http://localhost:3000"
        tokens = env.get("MAINTAINER_TOKENS")
        if tokens is None:  # v1 name, still honoured
            tokens = env.get("VENUES_API_TOKENS", "")
        return cls(
            database_url=env.get("DATABASE_URL", "").strip() or cls.database_url,
            public_url=public_url,
            allowed_email_domains=[d.lower().lstrip("@") for d in _list(env.get("ALLOWED_EMAIL_DOMAINS", "hsbi.de"))] or ["hsbi.de"],
            registration_open=_bool(env.get("REGISTRATION_OPEN"), default=True),
            demo_mode=_bool(env.get("DEMO_MODE")),
            demo_owner_email=(env.get("DEMO_OWNER_EMAIL") or "").strip().lower() or None,
            demo_hours=int(env.get("DEMO_HOURS", "24") or 24),
            admin_emails={e.lower() for e in _list(env.get("ADMIN_EMAILS"))},
            maintainer_tokens=parse_tokens(tokens),
            session_days=int(env.get("SESSION_DAYS", "30") or 30),
            cookie_secure=_bool(env.get("COOKIE_SECURE"), default=public_url.lower().startswith("https://")),
            smtp_host=env.get("SMTP_HOST", "").strip() or None,
            smtp_port=int(env.get("SMTP_PORT", "1025") or 1025),
            smtp_user=env.get("SMTP_USER") or None,
            smtp_password=env.get("SMTP_PASSWORD") or None,
            smtp_from=env.get("SMTP_FROM", "").strip() or cls.smtp_from,
            smtp_starttls=_bool(env.get("SMTP_STARTTLS")),
            openalex_mailto=env.get("OPENALEX_MAILTO") or None,
            openalex_api_key=env.get("OPENALEX_API_KEY") or None,
            s2_api_key=env.get("S2_API_KEY") or None,
            ollama_api_key=(env.get("OLLAMA_API_KEY") or "").strip() or None,
            ollama_base_url=(env.get("OLLAMA_BASE_URL") or "").strip() or "https://ollama.com/v1",
            assistant_model=(env.get("ASSISTANT_MODEL") or "").strip() or "kimi-k3",
            assistant_models=_list(env.get("ASSISTANT_MODELS")),
            hermes_model=(env.get("HERMES_MODEL") or "").strip() or "kimi-k3",
            hermes_base_url=(env.get("HERMES_BASE_URL") or env.get("OLLAMA_BASE_URL") or "").strip() or "https://ollama.com/v1",
            import_v1_sqlite=env.get("IMPORT_V1_SQLITE") or None,
            roll_forward_hours=float(env.get("ROLL_FORWARD_HOURS", "6") or 0),
        )


settings = Settings.from_env()
