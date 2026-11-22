#!/bin/sh
# Creates .env: random secrets + your Ollama key and admin email(s).
# Nothing is written until every answer is in, so stopping halfway (Ctrl+C) leaves no half-filled file.
set -e
cd "$(dirname "$0")"
if [ -f .env ]; then
  echo ".env exists already. Edit it, or delete it and run this again."
  exit 0
fi

# Reuse an Ollama key already saved in web/.env.local (also if that line is still commented out)
key=$(sed -n 's/^[# ]*OLLAMA_API_KEY=//p' web/.env.local 2>/dev/null | grep -v '^<' | head -1 || true)
if [ -n "$key" ]; then
  echo "Found an Ollama key in web/.env.local; using it."
else
  printf "Ollama API key (https://ollama.com/settings/keys): "
  read -r key
fi
if [ -z "$key" ]; then
  echo "No key entered. Nothing was written."
  exit 1
fi
printf "Admin email(s), comma-separated (e.g. you@hsbi.de): "
read -r admins
printf "Is this your own computer, for development (live reload when you edit code)? [Y/n] "
read -r dev

CB_KEY="$key" CB_ADMINS="$admins" CB_DEV="$dev" python3 - <<'PY'
import os, re, secrets
vals = {
    "OLLAMA_API_KEY": os.environ["CB_KEY"].strip(),
    "ADMIN_EMAILS": os.environ["CB_ADMINS"].replace(" ", ""),
    "HERMES_API_TOKEN": secrets.token_urlsafe(32),
    "POSTGRES_PASSWORD": secrets.token_urlsafe(32),
}
def fmt(v):  # quote only when docker compose would otherwise misread the value
    return "'" + v + "'" if re.search(r"[\s#\"'$`\\]", v) and "'" not in v else v
lines = []
for line in open(".env.example"):
    name = line.split("=", 1)[0]
    lines.append(f"{name}={fmt(vals[name])}\n" if not line.startswith("#") and name in vals else line)
if os.environ.get("CB_DEV", "").strip().lower() not in ("n", "no"):
    lines.append("\n# Development mode: code is mounted and reloads on save (remove this line on a server)\n")
    lines.append("COMPOSE_FILE=docker-compose.yml:docker-compose.dev.yml\n")
fd = os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # owner-only, never overwrites
with os.fdopen(fd, "w") as f:
    f.writelines(lines)
PY
echo "Created .env."
echo "Start everything with:  docker compose up -d --build"
echo "Then open http://localhost:3000 (site) and http://localhost:8025 (test inbox for the confirmation mail)."
