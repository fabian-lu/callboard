#!/bin/sh
# Switch the local stack between
#   dev   code mounted, live reload when you save (slower in the browser)
#   prod  optimized build, fast (rebuild after code changes)
# Your data is kept either way.
set -e
cd "$(dirname "$0")"
[ -f .env ] || { echo "No .env yet. Run ./setup.sh first."; exit 1; }
LINE='COMPOSE_FILE=docker-compose.yml:docker-compose.dev.yml'
case "$1" in
  dev)
    grep -q "^$LINE" .env || { sed -i.bak "s|^# *$LINE|$LINE|" .env; grep -q "^$LINE" .env || printf '\n%s\n' "$LINE" >> .env; }
    rm -f .env.bak
    docker compose up -d --remove-orphans
    echo "Dev mode: edit code and the site reloads by itself.";;
  prod)
    sed -i.bak "s|^$LINE|# $LINE|" .env; rm -f .env.bak
    docker compose up -d --build --remove-orphans
    echo "Production mode: fast. After code changes run ./mode.sh prod again.";;
  *)
    grep -q "^$LINE" .env && echo "Currently: dev" || echo "Currently: prod"
    echo "Usage: ./mode.sh dev | prod";;
esac
