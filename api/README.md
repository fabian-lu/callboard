# Callboard API (v2)

FastAPI + PostgreSQL (SQLAlchemy Core, psycopg 3). Contract: [`../docs/api-v2.md`](../docs/api-v2.md);
interactive docs at `/api/docs`. Tables are created on startup (no migrations yet); an empty catalogue is filled
from `seed/*.yaml`, or from a v1 SQLite file when `IMPORT_V1_SQLITE` is set.

## Environment

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://callboard:callboard@localhost:5433/callboard` | |
| `PUBLIC_URL` | `http://localhost:3000` | Links in mails, `calendar_url`, CSRF origin check, cookie `Secure` flag |
| `ALLOWED_EMAIL_DOMAINS` | `hsbi.de` | Comma list; subdomains match |
| `ADMIN_EMAILS` | – | Comma list, case-insensitive; role `admin` at registration/login |
| `MAINTAINER_TOKENS` | – | `hermes:<token>,other:<token>` (v1's `VENUES_API_TOKENS` is still read as fallback) |
| `SESSION_DAYS` | `30` | Session lifetime; renewed when half of it has passed |
| `COOKIE_SECURE` | auto | `true` when `PUBLIC_URL` is https |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` | – / `1025` / – / – | No `SMTP_HOST`: mails are only logged (`log.warning`, incl. the link). Port 465 = implicit TLS |
| `SMTP_FROM` | `Callboard <no-reply@callboard.local>` | |
| `SMTP_STARTTLS` | `false` | |
| `OPENALEX_MAILTO`, `OPENALEX_API_KEY` | – | Sent to OpenAlex when set (without a key OpenAlex grants a small shared daily budget) |
| `S2_API_KEY` | – | Semantic Scholar `x-api-key` |
| `IMPORT_V1_SQLITE` | – | Path to a v1 `venues.db`; imported once into an empty catalogue instead of the seed files |
| `ROLL_FORWARD_HOURS` | `6` | Interval of the roll-forward loop (projects next editions, purges expired sessions/cache); `0` = off |

## Run locally

```sh
docker run -d --name callboard-pg-test -e POSTGRES_USER=callboard -e POSTGRES_PASSWORD=callboard \
  -e POSTGRES_DB=callboard -p 127.0.0.1:5433:5432 postgres:16-alpine
cd api
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements-dev.txt
MAINTAINER_TOKENS=hermes:dev-token ADMIN_EMAILS=you@hsbi.de .venv/bin/uvicorn app.main:app --reload --port 8000
```

Register at `POST /api/auth/register`; without `SMTP_HOST` the confirmation link appears in the server log.
`python -m app.seed --reset` wipes the catalogue and reloads the seed files.

## Tests

```sh
cd api && .venv/bin/python -m pytest
```

Tests use a separate database `callboard_test` on the same server (created automatically;
override with `TEST_DATABASE_URL`). OpenAlex and Semantic Scholar are mocked with `respx`.

## Docker

`docker build -t callboard-api .` – runs as a non-root user, uvicorn on port 8000, healthcheck on `/healthz`.
