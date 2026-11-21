---
name: venues-site-dev
description: Change the code or design of the venues website (venues.cafe-ai.de) safely — edit in /srv/venues, preview on a private port, commit, deploy, verify, and roll back if anything breaks. For data changes (dates, venue texts) use the venue-tracker skill / API instead.
version: 1.0.0
metadata:
  hermes:
    tags: [web, deployment, docker, venues]
---

# Venues site development

The site runs as Docker container `venues-web`, built from the git repo **`/srv/venues`** (owned by you, `hermes`).
You can edit it, rebuild it and roll it back. The database lives in the Docker volume `venues_venues-data` and is
**not** part of the code — deploying code never touches the data.

## When to Use

- Fabian or Christoph ask for a change to the **website itself**: layout, colours, a new column/filter/view,
  a different sort, a bug fix, a new API endpoint, changes to how the calendar export works.
- **Not** for data. New dates, a corrected location, a better description, an extra example paper or even a new
  venue are API calls (see venue-tracker): `PATCH /api/venues/{id}`, `PUT /api/venues/{id}/editions/{year}`,
  `POST /api/venues`. No code change, no deploy needed.

## Layout

| Path | What |
|---|---|
| `static/index.html`, `static/style.css`, `static/app.js` | the whole frontend: plain HTML/CSS/JS, **no build step, no framework** |
| `app/main.py` | FastAPI routes (read API, write API, `/calendar.ics`, review queue, roll-forward loop) |
| `app/models.py` | Pydantic models = API schema. Stored JSON must keep validating |
| `app/core.py` | time zones, next/last-edition logic, projection of next cycles, review queue |
| `app/db.py`, `app/ics.py`, `app/seed.py` | storage, calendar feed, seed loader (only used on an empty DB) |
| `hermes/` | your skills (this file, venue-tracker) and SETUP.md |
| `.env` | API tokens. **Never print, edit or commit it** |

Design conventions: dark "departure board" header with split-flap day counters (`flaps()` in app.js) and yellow
signal colour; light content below; Archivo (display), Inter (text), JetBrains Mono (numbers/dates); field colours
via `.f-nlp/.f-ml/.f-dm/.f-stats/.f-bench`. Phones (≤680px) have their own block at the end of style.css. Every UI
change must work on both.

## Procedure

```bash
cd /srv/venues
git status --short            # must be clean; if not, stop and report what is uncommitted
BEFORE=$(git rev-parse --short HEAD)
```

1. **Edit** the files. Keep the change focused (one feature/fix per commit).
2. **Check syntax**:
   ```bash
   python3 -m py_compile app/*.py
   docker run --rm -v "$PWD/static:/s:ro" node:22-alpine node --check /s/app.js
   ```
3. **Preview** on a private port with seed data (the live site is untouched):
   ```bash
   docker build -q -t venues-preview . && docker rm -f venues-preview 2>/dev/null
   docker run -d --name venues-preview -p 127.0.0.1:8079:8000 -e VENUES_API_TOKENS=preview:preview venues-preview
   sleep 4; curl -sf http://127.0.0.1:8079/healthz && curl -s http://127.0.0.1:8079/api/venues | head -c 300; echo
   curl -s http://127.0.0.1:8079/ | grep -c 'app.js'      # page is served
   docker rm -f venues-preview
   ```
   For backend changes also exercise the endpoint you touched against the preview (use token `preview`).
   For visual changes, if you have a browser tool, open `http://127.0.0.1:8079` (and a ~390px-wide viewport for
   phones) and look at it before removing the preview.
4. **Commit**: `git add -A && git commit -m "<what and why, one line>"` (never `git add .env`; it is gitignored).
5. **Deploy and verify**:
   ```bash
   docker compose up -d --build
   sleep 5; curl -sf https://venues.cafe-ai.de/healthz && curl -s https://venues.cafe-ai.de/api/venues | head -c 200; echo
   docker logs --tail 30 venues-web
   ```
6. **If anything is wrong**, roll back immediately and redeploy:
   ```bash
   git revert --no-edit HEAD && docker compose up -d --build
   ```
7. **Report** (one short message): what changed, the commit (`git log -1 --oneline`), and that they can say
   "undo the last venues change" to revert it.

To undo an earlier change on request: `git log --oneline -10`, then `git revert --no-edit <hash>` + rebuild.

## Rules

- Ask before large redesigns or anything that removes features; small requested changes you just do.
- Never `docker compose down -v`, never remove or recreate the `venues_venues-data` volume, never edit `.env`.
- Models are stored as JSON in SQLite and validated strictly (`extra="forbid"`): add new fields as **optional with
  a default**; never rename/remove a field without migrating the stored data (write a one-off script, back up first
  with `docker cp venues-web:/data/venues.db /srv/venues-backup-$(date +%F).db`).
- If you change an API used by the venue-tracker skill, update `hermes/venue-tracker/SKILL.md` in the same commit
  and copy it to `~/.hermes/skills/research/venue-tracker/`.
- No new build tools, frameworks or CDNs; keep it plain HTML/CSS/JS.
- The preview container must always be removed afterwards.

## Pitfalls

- Static files are baked into the image: a change only goes live after `docker compose up -d --build`.
- Browsers cache `app.js`/`style.css`; if a change "doesn't show", hard-reload. (Bump `?v=` query strings in
  `index.html` for big frontend changes.)
- Your terminal commands time out after ~3 minutes; `docker build` normally takes < 1 min (cached layers).
