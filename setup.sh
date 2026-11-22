#!/bin/sh
# Creates .env with random secrets and asks for the two things only you know.
set -e
cd "$(dirname "$0")"
[ -f .env ] && { echo ".env exists already; edit it directly (or delete it and run this again)."; exit 0; }
cp .env.example .env
rand() { python3 -c "import secrets; print(secrets.token_urlsafe(32))"; }
sed -i.bak "s|^HERMES_API_TOKEN=.*|HERMES_API_TOKEN=$(rand)|; s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(rand)|" .env

# Reuse an Ollama key already pasted into web/.env.local (also if that line is still commented out)
key=$(sed -n 's/^[# ]*OLLAMA_API_KEY=//p' web/.env.local 2>/dev/null | grep -v '^<' | head -1)
if [ -n "$key" ]; then
  echo "Using the Ollama key from web/.env.local."
else
  printf "Ollama API key (https://ollama.com/settings/keys): "; read -r key
fi
sed -i.bak "s|^OLLAMA_API_KEY=.*|OLLAMA_API_KEY=$key|" .env

printf "Admin email(s), comma-separated (e.g. you@hsbi.de): "; read -r admins
sed -i.bak "s|^ADMIN_EMAILS=.*|ADMIN_EMAILS=$admins|" .env
rm -f .env.bak; chmod 600 .env
echo "Done. Start everything with:  docker compose up -d --build"
echo "Then open http://localhost:3000 (site) and http://localhost:8025 (test inbox)."
