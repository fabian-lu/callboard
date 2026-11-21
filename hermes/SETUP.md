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

## One-time setup: from the dashboard, no terminal (≈ 3 minutes)

Hermes reads its API token straight from `/srv/venues/.env` (it owns that folder), so no key needs entering.

**1. Install the skills.** Dashboard → **Chat** (or Telegram), send:

> Install the two skills in /srv/venues/hermes — copy the folders venue-tracker and venues-site-dev into
> ~/.hermes/skills/research/ (create it if needed). Then list your skills to confirm both are there.

**2. Reload.** Dashboard → **System** → Gateway → **Restart**, so all sessions and the scheduler see the new skills.
Then check **Skills**: `venue-tracker` and `venues-site-dev` should be listed and enabled.

**3. Create the weekly job.** Back in **Chat**, send:

> Every Monday at 07:00, run the weekly venue check using the venue-tracker skill. Deliver to Telegram, and only
> message me if something changed. Name the job venue-check.

(Asking in chat lets Hermes attach the skill to the job properly. The **Cron** page can do the same with
schedule `0 7 * * 1`, delivery Telegram, and a prompt starting "Load the venue-tracker skill and …".)

**4. First run.** Dashboard → **Cron** → `venue-check` → **Trigger now**. Nothing has been checked yet, so the
first runs have about 30 items to work through, 15 per run. Watch https://venues.cafe-ai.de → **Changes**.

<details><summary>Same thing in a terminal</summary>

```bash
ssh connect-christoph-ionos
su - hermes
mkdir -p ~/.hermes/skills/research
cp -r /srv/venues/hermes/venue-tracker /srv/venues/hermes/venues-site-dev ~/.hermes/skills/research/
hermes cron create "0 7 * * 1" "Run the weekly venue check." --name venue-check --skill venue-tracker --deliver telegram
exit; systemctl restart hermes-gateway
su - hermes -c "hermes cron run venue-check"
```
</details>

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
- **`401` in a run.** The token in `/srv/venues/.env` was changed or removed. The `hermes:` entry must exist, and after changing it run `docker compose up -d`.
- **Site down after a code change.** As `hermes`: `cd /srv/venues && git revert --no-edit HEAD && docker compose up -d --build`.
- **Hermes can't search the web.** Run `hermes doctor` and check that the web tools are enabled.
