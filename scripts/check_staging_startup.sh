#!/usr/bin/env bash
# Only synthetic settings enter the isolated backend. Never echo container output.
set -euo pipefail
image=${1:?Supply the built backend image}
[[ "$image" != -* ]] || exit 2
image=$(docker image inspect --format '{{.Id}}' "$image")
canary=$(openssl rand -hex 24)
container=''
cleanup() {
  if [[ -n "$container" ]]; then docker rm -fv "$container" >/dev/null; fi
}
trap cleanup EXIT

expect_rejection() {
  local label=$1 expected=$2 status logs
  shift 2
  container=$(docker run -d --network none \
    -e APP_ENV=staging -e COPILOT_PUBLIC_ORIGIN=https://staging.example.com \
    -e LLM_PROVIDER=fake -e PGHOST=localhost -e POSTGRES_PASSWORD="$canary" \
    "$@" "$image")
  if ! status=$(timeout 45 docker wait "$container"); then
    echo "Expected startup rejection for $label within 45 seconds" >&2
    exit 1
  fi
  logs=$(docker logs "$container" 2>&1)
  if [[ "$logs" == *"$canary"* ]]; then
    echo "Synthetic credential appeared in startup logs" >&2
    exit 1
  fi
  if [[ "$status" != 3 || "$logs" != *"$expected"* || "$logs" == *"Application startup complete"* ]]; then
    echo "Unexpected backend startup outcome for $label" >&2
    exit 1
  fi
  cleanup
  container=''
  echo "Rejected $label without logging the synthetic credential"
}

expect_rejection "missing database URL" "Configure a complete PostgreSQL DATABASE_URL secret"
expect_rejection "missing CA bundle" "Configure verified database TLS" \
  -e DATABASE_URL="postgresql+psycopg://demo:$canary@db.example.com/demo"
