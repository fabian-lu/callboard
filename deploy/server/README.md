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
    AUTO_LOGIN_EMAIL=<account email>   # demo mode: everyone past the site password is signed in as this account

Update after a push:

    cd /srv/callboard && docker compose up -d --build

Change the site password:

    printf 'fabian:%s\n' "$(openssl passwd -apr1 'NEW PASSWORD')" > deploy/server/htpasswd
    docker compose restart gate

The old v1 (`/srv/venues`, container venues-web) is stopped, not deleted; its data volume
`venues_venues-data` and backups in `/srv/venues-backups` stay.

Demo mode (`AUTO_LOGIN_EMAIL`) is on since 2026-12-01 for showing Callboard: it also
avoids repeated password prompts, which happen when the app answers "not signed in"
(401) behind basic auth. Remove the line from `.env` and run `docker compose up -d api`
to switch it off; never use it without the basic-auth gate.
