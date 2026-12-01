#!/bin/sh
# Callboard's Hermes container: configure on every start, then run the gateway (which runs the cron jobs).
# Runs as the `hermes` user (the image's wrapper drops privileges), HERMES_HOME=/opt/data.
set -eu

: "${CALLBOARD_API_URL:=http://api:8000}"
: "${HERMES_MODEL:=kimi-k3}"
: "${HERMES_PROVIDER:=ollama-cloud}"
: "${HERMES_BASE_URL:=https://ollama.com/v1}"
: "${CALLBOARD_TASKS_SCHEDULE:=0 7,19 * * *}"
: "${CALLBOARD_WEEKLY_SCHEDULE:=0 6 * * 1}"
: "${CALLBOARD_DELIVER:=local}"
export HERMES_MODEL HERMES_PROVIDER HERMES_BASE_URL

if [ -z "${CALLBOARD_API_TOKEN:-}" ]; then
  echo "[callboard] CALLBOARD_API_TOKEN is not set; Hermes cannot write to the catalogue." >&2
fi

# 1. model + terminal settings in config.yaml (the image seeds a default config on first boot)
"$HERMES_PYTHON" - <<'PY'
import os, pathlib
from ruamel.yaml import YAML          # what Hermes itself uses; keeps the comments in config.yaml
from ruamel.yaml.comments import CommentedMap
y = YAML()
p = pathlib.Path(os.environ["HERMES_HOME"]) / "config.yaml"
cfg = (y.load(p.read_text()) if p.exists() else None) or CommentedMap()
m = cfg.setdefault("model", {})
m["default"] = os.environ["HERMES_MODEL"]
m["provider"] = os.environ["HERMES_PROVIDER"]
m["base_url"] = os.environ["HERMES_BASE_URL"]
m["api_mode"] = "chat_completions"
cfg.setdefault("terminal", {})["backend"] = "local"
with p.open("w") as f:
    y.dump(cfg, f)
PY

# 2. secrets: provider key into Hermes' .env, API access into a file the skill sources
umask 077
touch "$HERMES_HOME/.env"
if [ -n "${OLLAMA_API_KEY:-}" ] && ! grep -q '^OLLAMA_API_KEY=' "$HERMES_HOME/.env"; then
  echo "OLLAMA_API_KEY=$OLLAMA_API_KEY" >> "$HERMES_HOME/.env"
fi
printf 'CALLBOARD_API_URL=%s\nCALLBOARD_API_TOKEN=%s\nexport CALLBOARD_API_URL CALLBOARD_API_TOKEN\n' \
  "$CALLBOARD_API_URL" "${CALLBOARD_API_TOKEN:-}" > "$HERMES_HOME/callboard.env"
# The agent's shell runs with HOME=$HERMES_HOME/home (Hermes >= 0.23), and the skill sources ~/callboard.env.
mkdir -p "$HERMES_HOME/home"
cp "$HERMES_HOME/callboard.env" "$HERMES_HOME/home/callboard.env"
umask 022

# 3. skills from the repo (overwritten on each start so repo updates apply)
mkdir -p "$HERMES_HOME/skills/callboard"
cp -R /bootstrap/skills/. "$HERMES_HOME/skills/callboard/"

# 4. scheduled jobs (created once)
jobs="$(hermes cron list --all 2>/dev/null || true)"
echo "$jobs" | grep -q "callboard-tasks" || hermes cron create "$CALLBOARD_TASKS_SCHEDULE" \
  "Work the Callboard task queue (section A of the callboard-maintainer skill). If there are no open tasks, answer only [SILENT]." \
  --name callboard-tasks --skill callboard-maintainer --deliver "$CALLBOARD_DELIVER" || echo "[callboard] could not create callboard-tasks job" >&2
echo "$jobs" | grep -q "callboard-weekly" || hermes cron create "$CALLBOARD_WEEKLY_SCHEDULE" \
  "Run the weekly Callboard check: tasks first, then the review queue (sections A, B, C of the callboard-maintainer skill)." \
  --name callboard-weekly --skill callboard-maintainer --deliver "$CALLBOARD_DELIVER" || echo "[callboard] could not create callboard-weekly job" >&2

echo "[callboard] Hermes configured: model=$HERMES_MODEL via $HERMES_PROVIDER, API=$CALLBOARD_API_URL"
exec hermes gateway run
