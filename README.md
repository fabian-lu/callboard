# venues.

Overview of the publication venues we care about (NLP, ML/AI, data mining & IR, statistics): tier, what gets
published, example papers, acceptance rate, h5-index, and every edition's dates and deadlines, with
estimated dates marked `≈` until they are announced. List / calendar / year views, `.ics` export and
subscription, and a small write API.

**Keeping dates current:** the app projects every conference's next cycle by itself as soon as its last
known deadline passes (same weekday, one year later, marked estimated, every 6 h). Hermes runs weekly,
works only through `GET /api/review-queue`, and replaces estimates with official dates. See
[`hermes/SETUP.md`](hermes/SETUP.md).

## Run locally

```bash
./run-local.sh            # http://127.0.0.1:8077  (write token: dev), API docs at /api/docs
```

The SQLite DB (`data/venues.db`) is created and seeded from `seed/` on first start.
`python -m app.seed --reset` wipes it and reseeds (this discards API edits).

## Layout

| Path | What |
|---|---|
| `app/main.py` | FastAPI routes (read, write, `calendar.ics`, review queue) |
| `app/core.py` | time zones (AoE…), derived next/last dates, diffs, review queue |
| `app/db.py` | SQLite store + change log |
| `app/ics.py` | iCalendar feed |
| `static/` | the site (plain HTML/CSS/JS, no build) |
| `seed/venues.yaml` | curated descriptions, scope, submission notes, example papers |
| `seed/metrics.yaml` | acceptance rates, h5-index, extra example papers (researched 2026-11-21) |
| `seed/editions.yaml` | editions and dates (researched 2026-11-21) |
| `hermes/venue-tracker/SKILL.md` | the Hermes skill for the weekly update |
| `hermes/SETUP.md` | how to install the skill + weekly job on the server |

## Deploy (IONOS box, behind the shared nginx-proxy)

Live at https://venues.cafe-ai.de. On the server the app is the git repo `/srv/venues` (owned by `hermes`, who can
also change and redeploy it; see `hermes/venues-site-dev/SKILL.md`). First-time setup:

```bash
cp .env.example .env      # real tokens: python3 -c "import secrets; print(secrets.token_urlsafe(32))"
docker compose up -d --build
```

Needs a DNS `A` record for `venues.cafe-ai.de` → `213.165.65.186`; the proxy issues the certificate.
The database lives in the `venues-data` volume, so rebuilding the image keeps all edits.

## API in one minute

Reads are public, writes need `Authorization: Bearer <token>` (tokens are `name:token` pairs in
`VENUES_API_TOKENS`; the name is logged as the author of every change).

```bash
curl -s https://venues.cafe-ai.de/api/review-queue
curl -s -X PATCH https://venues.cafe-ai.de/api/venues/icml/editions/2027 \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"source":"https://icml.cc/...","dates":[{"kind":"paper","date":"2027-01-21","status":"confirmed"}]}'
```

Dates inside an edition merge by `(kind, label)`. `PUT` creates or replaces an edition, and `POST …/verify` records a
check with no change. `GET /api/changes` is the audit log, also shown in the site's Log tab.
