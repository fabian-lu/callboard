# Setting up Hermes for the venue tracker

## Who does what

| Part | Job | When |
|---|---|---|
| **The app** | When a conference's last known deadline passes, it creates next year's edition with projected dates (same weekday, one year later, marked ≈ estimated). | by itself, every 6 h |
| **Hermes** | Works through the app's *review queue*: only editions that still have estimated dates, or that haven't been checked in a month. It looks them up on the official sites and writes confirmed dates through the API. | weekly, Monday 07:00 |
| **You** | Nothing. You get a Telegram message only when something changed. You can also just tell Hermes things ("ICML extended the deadline to 30 Jan, update venues"). | when you like |

So nobody re-checks everything. The app keeps a next cycle on record, and Hermes only touches what is still estimated.

## One-time setup (on the IONOS box)

All commands below run from your laptop. `connect-christoph-ionos` is the SSH alias.

**1. Give Hermes a write token for the app.** In the app's `.env` on the server (`/root/venues/.env`):

```bash
VENUES_API_TOKENS=hermes:<long-random-token>,fabian:<another-token>
```

Generate tokens with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`, then run
`cd /root/venues && docker compose up -d` to apply them.

**2. Install the skill** (Hermes reads skills from `~/.hermes/skills/`):

```bash
scp -r hermes/venue-tracker connect-christoph-ionos:/home/hermes/.hermes/skills/research/
ssh connect-christoph-ionos 'chown -R hermes:hermes /home/hermes/.hermes/skills/research/venue-tracker'
```

**3. Give Hermes the token.** It goes in Hermes' secret store, `~/.hermes/.env`, which the model never sees.
Then restart the gateway, which is the process that runs scheduled jobs:

```bash
ssh connect-christoph-ionos
echo 'VENUES_API_TOKEN=<the hermes token from step 1>' >> /home/hermes/.hermes/.env
systemctl restart hermes-gateway
```

**4. Create the weekly job** as the `hermes` user:

```bash
su - hermes
hermes cron create "0 7 * * 1" "Run the weekly venue check." \
  --name venue-check --skill venue-tracker --deliver telegram
hermes cron list
```

Or just write to Hermes on Telegram: *"Every Monday at 7:00 run the weekly venue check with the venue-tracker
skill. Only message me if something changed."*

**5. Run it once now** so the seed data gets its first check:

```bash
hermes cron run venue-check
```

The site's **Changes** tab then shows every edit by `hermes`, with its source link. The first few weeks the
queue is longer, because nothing has been checked yet. Hermes does at most 15 venues per run, so it catches up
within about two to three weeks. After that most weeks are silent.

## Day to day

| Want to… | Do |
|---|---|
| see what Hermes would look at next | open `https://venues.cafe-ai.de/api/review-queue` |
| run the check now | `hermes cron run venue-check` (as `hermes`), or `/cron run venue-check` in Telegram |
| pause / resume | `hermes cron pause venue-check` / `hermes cron resume venue-check` |
| change the day/time | `hermes cron edit venue-check --schedule "0 7 * * 4"` |
| read past runs | `~hermes/.hermes/cron/output/` |
| fix something by hand | edit via the API docs at `https://venues.cafe-ai.de/api/docs` ("Authorize" with your own token) |

## If something looks off

- **No Telegram messages at all.** That's normal when nothing changed, because Hermes replies `[SILENT]`. Check
  the Changes tab or `~hermes/.hermes/cron/output/` to see that it ran.
- **`401` in the run output.** The token in `~hermes/.hermes/.env` doesn't match the app's `.env`. After fixing
  it, restart the gateway.
- **Hermes can't search the web.** Run `hermes doctor` as `hermes` and check that the web tools are enabled.
- **A wrong date got confirmed.** Fix it in `/api/docs`. Your token's name is logged as the author, and Hermes
  won't overwrite a confirmed date with a guess.
