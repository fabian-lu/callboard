#!/bin/sh
# Local dev server: http://127.0.0.1:8077  (write token: "dev")
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; }
VENUES_API_TOKENS=${VENUES_API_TOKENS:-dev:dev} exec .venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8077
