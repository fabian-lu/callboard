# Callboard

Where and when to publish. Researchers describe their work (or upload a draft / paste an arXiv, OpenReview or DOI link), see the conferences and journals where similar papers were published, compare candidate venues in a manuscript workspace with Bayesian acceptance intervals and sequential fallback plans, follow the outlets they like, and get every deadline in a personal calendar feed. A shared catalogue of venues and dates is kept current by [Hermes](https://github.com/NousResearch/hermes-agent), which ships with the stack, and every confirmed date is verified against its cited official webpage.

Built for Hochschule Bielefeld (HSBI): only `@hsbi.de` addresses can register (configurable).

## Start it

```bash
git clone https://github.com/fabian-lu/callboard.git && cd callboard
./setup.sh                       # creates .env: random secrets + asks for your Ollama key and admin email
docker compose up -d --build
```

| | |
|---|---|
| Site | http://localhost:3000 |
| Test inbox (confirmation mails) | http://localhost:8025 |
| API docs | http://localhost:3000/api/docs |
| Hermes dashboard (optional, `HERMES_DASHBOARD=1`) | http://localhost:9119 |

Register with your HSBI address, click the link in the test inbox, and you're in. Addresses in `ADMIN_EMAILS` get
the admin page.

## What runs

```
browser ──▶ web (Next.js, :3000) ──/api, /cal──▶ api (FastAPI) ──▶ db (PostgreSQL)
              │                                        ▲
              └─ /api/copilotkit: assistant ─ Ollama   │ maintainer token (catalogue + task queue only)
                                                       │
                                     hermes (new tasks within a minute; followed venues daily) ─ Ollama
```

| Service | What it does |
|---|---|
| `web` | The site, plus the in-app assistant ([CopilotKit](https://github.com/CopilotKit/CopilotKit)). The assistant's tools run in the user's browser and call the API with that user's session, so it can only do what the user can do. |
| `api` | Accounts, boards, research profiles, calendar feeds, venue recommendations (from [OpenAlex](https://openalex.org)), the shared catalogue and the task queue. Contract: [`docs/api-v2.md`](docs/api-v2.md). |
| `db` | PostgreSQL. |
| `hermes` | Official Hermes image, configured on start by `hermes/bootstrap/start.sh`: model, the `callboard-maintainer` skill, one daily cron job, and a small task poller (no LLM) that starts that job within a minute of a new task. It researches venues users added and keeps the venues users follow up to date from official sites. It never sees user chats or profiles. |
| `mailpit` | Catches outgoing mail locally. In production set `SMTP_*` in `.env`. |

## How dates stay current

1. The API projects each conference's next cycle as soon as its last known deadline passes (same weekday, one year
   later, marked ≈ estimated).
2. Users (or their assistant) add missing venues and can request a date check. Both create tasks.
3. Hermes starts on a new task within about a minute. Once a day it works the open tasks and then the venues that
   users follow: each user chooses in their settings how often (every 1, 3 or 7 days, default 3), and a venue is due
   when it was not checked within the shortest interval among its followers. Venues nobody follows are not checked
   (their next cycle is still projected).
4. Hermes writes confirmed dates with their source, and everything lands in the public change log (`/changes`).

## Development

```bash
# database for development
docker run -d --name callboard-pg -e POSTGRES_USER=callboard -e POSTGRES_PASSWORD=callboard -e POSTGRES_DB=callboard -p 127.0.0.1:5433:5432 postgres:16-alpine
# API on :8100
cd api && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && MAINTAINER_TOKENS=hermes:dev .venv/bin/uvicorn app.main:app --reload --port 8100
# web on :3000 (put OLLAMA_API_KEY in web/.env.local for the assistant)
cd web && npm install && npm run dev
```

Moving data from the old single-user site (v1): put its `venues.db` into `import/` and set
`IMPORT_V1_SQLITE=/import/venues.db` before the first start.

The v1 site (venues.cafe-ai.de) is the `v1` tag.
