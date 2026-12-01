#!/bin/sh
# Isolated stack for the agent benchmark.  Usage: stack.sh <n> up|blind|down|exec ...
# Needs OLLAMA_API_KEY in the environment (or in ../../.env, read without printing it).
set -eu
here="$(cd "$(dirname "$0")" && pwd)"; root="$(cd "$here/../.." && pwd)"
n="$1"; cmd="$2"; shift 2
export COMPOSE_PROJECT_NAME="cbeval$n" EVAL_API_PORT="$((8130 + n))"
export HERMES_IMAGE="nousresearch/hermes-agent@sha256:3e9fe4c6ef36490f43aa0d0d80f9df64e9c92a576eee3042f1a97c8813c05355"
export HERMES_MODEL="${HERMES_MODEL:-kimi-k3}"
state="$here/../cache/agent_benchmark/stack$n"; mkdir -p "$state"; chmod 700 "$state"
[ -f "$state/tokens" ] || { printf 'HERMES_API_TOKEN=%s\nEVAL_TOKEN=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" > "$state/tokens"; chmod 600 "$state/tokens"; }
. "$state/tokens"; export HERMES_API_TOKEN EVAL_TOKEN
if [ -z "${OLLAMA_API_KEY:-}" ] && [ -f "$root/.env" ]; then
  OLLAMA_API_KEY="$(grep -m1 '^OLLAMA_API_KEY=' "$root/.env" | cut -d= -f2- | tr -d '"'"'")"; export OLLAMA_API_KEY
fi
dc() { docker compose -p "cbeval$n" --project-directory "$root" -f "$root/docker-compose.yml" -f "$here/docker-compose.eval.yml" --env-file /dev/null "$@"; }
case "$cmd" in
  up)    dc up -d --build db api ;;
  agent) dc up -d hermes ;;
  down)  dc down -v ;;
  exec)  dc exec -T "$@" ;;
  logs)  dc logs "$@" ;;
  port)  echo "$EVAL_API_PORT" ;;
  token) echo "$EVAL_TOKEN" ;;
  *) echo "unknown command $cmd" >&2; exit 2 ;;
esac
