#!/bin/sh
# Callboard's Hermes container: configure on every start, start the task poller, then run the gateway (which runs
# the daily cron job). Runs as the `hermes` user (the image's wrapper drops privileges), HERMES_HOME=/opt/data.
# Hermes checks only venues that users follow: open tasks right away (poller), followed venues once a day.
set -eu

: "${CALLBOARD_API_URL:=http://api:8000}"
: "${HERMES_MODEL:=kimi-k3}"
: "${HERMES_PROVIDER:=ollama-cloud}"
: "${HERMES_BASE_URL:=https://ollama.com/v1}"
: "${CALLBOARD_TASKS_SCHEDULE:=0 7 * * *}"
: "${CALLBOARD_DELIVER:=local}"
: "${CALLBOARD_TASK_POLL_SECONDS:=15}"   # how often the task poller looks for new user requests; 0 turns it off
export HERMES_MODEL HERMES_PROVIDER HERMES_BASE_URL

TASKS_PROMPT="Work the open Callboard tasks, then the due entries of the review queue of followed venues (sections A, B and C of the callboard-maintainer skill). If there was nothing to do, answer only [SILENT]."
TRIGGERED="$HERMES_HOME/callboard-triggered-tasks"   # ids of the tasks the poller has started a run for

job_info() {  # "<id> <schedule>" of the cron job with exactly this name (empty when there is none)
  hermes cron list --all 2>/dev/null | "$HERMES_PYTHON" -c '
import re, sys
want, job, name, schedule = sys.argv[1], None, None, ""
for line in sys.stdin:
    m = re.match(r"\s*([0-9a-f]{12}) \[", line)
    if m:
        if name == want:
            break
        job, name, schedule = m.group(1), None, ""
        continue
    key, _, value = line.strip().partition(" ")
    if key == "Name:":
        name = value.strip()
    elif key == "Schedule:":
        schedule = value.strip()
if job and name == want:
    print(job, schedule)
' "$1"
}

job_id() { job_info "$1" | cut -d' ' -f1; }

ensure_job() {  # name schedule prompt: create the job once; on later starts bring schedule and prompt up to date
  _info="$(job_info "$1")"
  if [ -z "$_info" ]; then
    hermes cron create "$2" "$3" --name "$1" --skill callboard-maintainer --deliver "$CALLBOARD_DELIVER" \
      || echo "[callboard] could not create the $1 job" >&2
    return 0
  fi
  _id="${_info%% *}"
  if [ "${_info#* }" = "$2" ]; then
    hermes cron edit "$_id" --prompt "$3" >/dev/null && _ok=1 || _ok=
  else
    hermes cron edit "$_id" --prompt "$3" --schedule "$2" >/dev/null && _ok=1 || _ok=
  fi
  if [ -n "$_ok" ]; then
    echo "[callboard] $1 ($_id): schedule $2, prompt up to date"
  else
    echo "[callboard] could not update the $1 job" >&2
  fi
}

remove_job() {  # name: remove the cron job if it exists
  _id="$(job_id "$1")"
  [ -n "$_id" ] || return 0
  if hermes cron remove "$_id" >/dev/null; then
    echo "[callboard] removed the $1 job ($_id)"
  else
    echo "[callboard] could not remove the $1 job" >&2
  fi
}

open_task_ids() {  # open tasks the poller has not started a run for yet ("12 15"); fails when the API cannot be read
  # the token goes to curl on stdin, so it never shows up in a process list or a log
  printf 'header = "Authorization: Bearer %s"\n' "${CALLBOARD_API_TOKEN:-}" \
    | curl -sf --max-time 30 -K - "$CALLBOARD_API_URL/api/maint/tasks?status=open" \
    | "$HERMES_PYTHON" -c '
import json, sys
try:
    tasks = json.load(sys.stdin)
except ValueError:
    sys.exit(1)
if not isinstance(tasks, list):
    sys.exit(1)
try:
    with open(sys.argv[1]) as f:
        seen = set(f.read().split())
except FileNotFoundError:
    seen = set()
print(" ".join(str(t["id"]) for t in tasks if t.get("status") == "open" and str(t["id"]) not in seen))
' "$TRIGGERED"
}

poll_ok=yes
waiting=
poll_tasks_once() {  # one look at the task queue; runs callboard-tasks (synchronously) when a new task is open
  if ! new="$(open_task_ids)"; then
    [ "$poll_ok" = no ] || echo "[callboard] task poller: cannot read the open tasks from $CALLBOARD_API_URL; will retry" >&2
    poll_ok=no
    return 0
  fi
  poll_ok=yes
  [ -n "$new" ] || return 0
  jid="$(job_id callboard-tasks)"
  if [ -z "$jid" ]; then
    echo "[callboard] task poller: there is no callboard-tasks job" >&2
    return 0
  fi
  [ "$waiting" = "$new" ] || echo "[callboard] new task(s) $new: running callboard-tasks now"
  out="$(hermes cron run "$jid" 2>&1)" || true   # returns when the run has ended
  case "$out" in
    *[Aa]"lready being fired"*)  # a scheduled run is busy; try again once it has ended (if the task is still open)
      [ "$waiting" = "$new" ] || echo "[callboard] callboard-tasks is running already; will try again after it"
      waiting="$new"
      return 0 ;;
  esac
  waiting=
  for t in $new; do echo "$t"; done >> "$TRIGGERED"   # a task that stays open never starts another run
  echo "[callboard] callboard-tasks for task(s) $new: $(printf '%s\n' "$out" | grep -m1 -E 'Ran now|Failed|resume|no longer' | sed 's/^ *//')"
}

poll_tasks() {
  set +e   # a failed poll must not end the loop
  while sleep "$CALLBOARD_TASK_POLL_SECONDS"; do
    poll_tasks_once
  done
}

# ---------------------------------------------------------------- main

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
#    When HERMES_BASE_URL points at Callboard's live LLM router (/api/maint/llm-proxy/v1), Hermes authenticates
#    with CALLBOARD_API_TOKEN so admins can switch Hermes' model and provider live from the Callboard UI.
umask 077
touch "$HERMES_HOME/.env"
case "$HERMES_BASE_URL" in
  */api/maint/llm-proxy/*) _llm_key="${CALLBOARD_API_TOKEN:-${OLLAMA_API_KEY:-}}" ;;
  *) _llm_key="${OLLAMA_API_KEY:-}" ;;
esac
if [ -n "$_llm_key" ]; then
  grep -v '^OLLAMA_API_KEY=' "$HERMES_HOME/.env" > "$HERMES_HOME/.env.tmp" 2>/dev/null || true
  mv "$HERMES_HOME/.env.tmp" "$HERMES_HOME/.env"
  printf 'OLLAMA_API_KEY=%s\n' "$_llm_key" >> "$HERMES_HOME/.env"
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

# 4. the daily job: created once; on every start schedule and prompt are set again, so changes reach existing installs.
#    Earlier versions also had a weekly job for the whole catalogue; Hermes now checks only followed venues.
ensure_job callboard-tasks "$CALLBOARD_TASKS_SCHEDULE" "$TASKS_PROMPT"
remove_job callboard-weekly

# 5. user requests (new venue, date check) are worked within about a minute instead of at the next scheduled run:
#    a small poller without LLM runs the callboard-tasks job once for every task id it has not seen before
if [ "$CALLBOARD_TASK_POLL_SECONDS" -gt 0 ] 2>/dev/null; then
  poll_tasks &
  echo "[callboard] task poller: checking for new tasks every ${CALLBOARD_TASK_POLL_SECONDS}s"
fi

echo "[callboard] Hermes configured: model=$HERMES_MODEL via $HERMES_PROVIDER, API=$CALLBOARD_API_URL"
exec hermes gateway run
