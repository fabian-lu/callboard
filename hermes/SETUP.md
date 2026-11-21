# Setting up Hermes for venues.cafe-ai.de

Hermes gets two skills:

| Skill | What Hermes can do with it | Example request |
|---|---|---|
| `venue-tracker` | keep **data** current through the API: confirm dates, add editions, fix locations and texts. Runs weekly by itself. | "ICML extended the deadline to 30 Jan" |
| `venues-site-dev` | change the **website code** in `/srv/venues`: edit, preview on a private port, commit, redeploy, roll back. | "add a column with the page limit", "make the board show 8 rows", "undo the last venues change" |

**Who does what with the dates:**
- **The app** projects each conference's next cycle as soon as the last known deadline passes (same weekday, one year later, marked ≈ estimated).
- **Hermes** checks weekly, but only what the app's review queue lists as due: estimated dates, or confirmed ones not checked for a month.
- **You** get a Telegram message only when something changed.

## Where things are on the server

| What | Where |
|---|---|
| App code (a git repo owned by `hermes`) | `/srv/venues` |
| Container | `venues-web` (`cd /srv/venues && docker compose up -d --build`) |
| API tokens | `/srv/venues/.env`, line `VENUES_API_TOKENS=hermes:<token>,fabian:<token>` |
| Database | Docker volume `venues_venues-data` (not in git, survives rebuilds) |
| Skills (source) | `/srv/venues/hermes/venue-tracker/`, `/srv/venues/hermes/venues-site-dev/` |

## One-time setup (≈ 5 minutes)

Log in and become the `hermes` user:

```bash
ssh connect-christoph-ionos
su - hermes
```

**1. Install both skills:**

```bash
mkdir -p ~/.hermes/skills/research
cp -r /srv/venues/hermes/venue-tracker /srv/venues/hermes/venues-site-dev ~/.hermes/skills/research/
```

**2. Give Hermes its API token.** This copies the `hermes` token from the app's `.env` into Hermes' secret store.
The model never sees it.

```bash
echo "VENUES_API_TOKEN=$(grep -o 'hermes:[^,]*' /srv/venues/.env | cut -d: -f2)" >> ~/.hermes/.env
exit                                   # back to root
systemctl restart hermes-gateway       # picks up the new env + skills
su - hermes
```

**3. Create the weekly job** (Mondays 07:00; reports to Telegram only when something changed):

```bash
hermes cron create "0 7 * * 1" "Run the weekly venue check." \
  --name venue-check --skill venue-tracker --deliver telegram
hermes cron list
```

**4. Run it once now.** Nothing has been checked yet, so the first runs have about 30 items to work through,
15 per run.

```bash
hermes cron run venue-check
```

Afterwards, https://venues.cafe-ai.de → **Changes** shows every edit by `hermes` with its source link.

## Using it

Just talk to Hermes on Telegram:

- *"Check the venues site for new deadlines now."* → venue-tracker
- *"NeurIPS 2027 will be in Vancouver, 6–12 Dec, deadline 12 May — update venues."* → venue-tracker
- *"On the venues site, sort the board by status instead of time."* → venues-site-dev: preview → commit → deploy,
  then it tells you the commit
- *"Undo the last venues change."* → `git revert` + redeploy

## Housekeeping

| Want to… | Do (as `hermes`) |
|---|---|
| see what the weekly job will look at | open https://venues.cafe-ai.de/api/review-queue |
| pause / resume / reschedule | `hermes cron pause venue-check` · `resume` · `hermes cron edit venue-check --schedule "0 7 * * 4"` |
| read past runs | `ls ~/.hermes/cron/output/` |
| see code changes Hermes made | `cd /srv/venues && git log --oneline` |
| edit data by hand | https://venues.cafe-ai.de/api/docs → "Authorize" with the `fabian` token from `/srv/venues/.env` |
| back up the database | `docker cp venues-web:/data/venues.db ~/venues-$(date +%F).db` |

## If something looks off

- **No Telegram messages.** Normal when nothing changed, because Hermes replies `[SILENT]`. Check the Changes tab.
- **`401` in a run.** The token in `~hermes/.hermes/.env` doesn't match `/srv/venues/.env`. Redo step 2 and restart the gateway.
- **Site down after a code change.** As `hermes`: `cd /srv/venues && git revert --no-edit HEAD && docker compose up -d --build`.
- **Hermes can't search the web.** Run `hermes doctor` and check that the web tools are enabled.
