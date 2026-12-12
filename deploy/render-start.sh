#!/usr/bin/env bash
set -euo pipefail

: "${RENDER_EXTERNAL_URL:?Render must provide the public HTTPS origin}"
: "${GHOSTQA_DATABASE_URL:?Set the Render Postgres connection string}"
: "${GHOSTQA_DEMO_PASSWORD_HASH:?Set the reviewer bcrypt password hash}"

# Terminal tools can add a newline when copying a hash.
hash="$GHOSTQA_DEMO_PASSWORD_HASH"
hash="${hash#"${hash%%[![:space:]]*}"}"
hash="${hash%"${hash##*[![:space:]]}"}"

if [[ ! "$hash" =~ ^\$2[aby]\$[0-9]{2}\$[./A-Za-z0-9]{53}$ ]]; then
    echo "Set GHOSTQA_DEMO_PASSWORD_HASH to the 60-character bcrypt hash only." >&2
    exit 1
fi
export GHOSTQA_DEMO_PASSWORD_HASH="$hash"

export PORT="${PORT:-10000}"
export GHOSTQA_DATABASE_URL="${GHOSTQA_DATABASE_URL/#postgresql:/postgresql+asyncpg:}"
export GHOSTQA_CORS_ORIGINS="[\"$RENDER_EXTERNAL_URL\"]"
export GHOSTQA_DEMO_ONLY=true GHOSTQA_DEMO_ALLOW_AI=false GHOSTQA_CONCURRENCY=1
export GHOSTQA_ALLOWED_HOSTS='["127.0.0.1"]'
export GHOSTQA_DEV_LOOPBACK=false GHOSTQA_ALLOW_WORKSHOP_LOOPBACK=true

caddy validate --config /app/deploy/render.Caddyfile --adapter caddyfile
alembic upgrade head

pids=()
cleanup() {
    kill "${pids[@]}" 2>/dev/null || true
    wait || true
}
trap cleanup EXIT
trap 'exit 0' TERM INT

uvicorn benchmarks.demo:app --host 127.0.0.1 --port 8765 --no-access-log &
pids+=("$!")
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log &
pids+=("$!")
caddy run --config /app/deploy/render.Caddyfile --adapter caddyfile &
pids+=("$!")

wait -n "${pids[@]}"
