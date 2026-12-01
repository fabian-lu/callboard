# Callboard on the IONOS server

Runs at https://venues.cafe-ai.de behind the shared nginx-proxy (ionos_christoph_server
repo), with basic auth in front of the whole site. Code: `/srv/callboard` on the server,
a git repo that the local repo pushes to (`git push server-v2 v2`).

Server-only files (not in git): `.env` and `deploy/server/htpasswd`.

`.env` on the server sets, besides the keys from `.env.example`:

    COMPOSE_FILE=docker-compose.yml:deploy/server/docker-compose.server.yml
    CALLBOARD_HOST=venues.cafe-ai.de
    PUBLIC_URL=https://venues.cafe-ai.de
    REGISTRATION_OPEN=false
    DEMO_MODE=true                      # start page: "Start a demo" (temporary account + tour)
    DEMO_OWNER_EMAIL=<account email>    # ... and "Continue as <owner>" without a password

Update after a push:

    cd /srv/callboard && docker compose up -d --build

Change the site password:

    printf 'fabian:%s\n' "$(openssl passwd -apr1 'NEW PASSWORD')" > deploy/server/htpasswd
    docker compose restart gate

The old v1 (`/srv/venues`, container venues-web) is stopped, not deleted; its data volume
`venues_venues-data` and backups in `/srv/venues-backups` stay.

Showcase mode (`DEMO_MODE`, since 2026-12-01): after the site password, a start page offers
"Start a demo" (a temporary account under @demo.invalid: the welcome interview, optionally
with an example researcher, then a guided tour; deleted after 24 hours or with "End demo")
and "Continue as <owner>". The site asks the app who is signed in via /api/session, which
never answers 401, so browsers do not ask for the site password again. Switch it off by
removing the two lines and running `docker compose up -d api`; never use it without the gate.
