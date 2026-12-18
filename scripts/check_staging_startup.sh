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

# Keep the same usable trust store and URL as the positive startup below.
# Only the query string should cause rejection in each isolated container.
ca=/etc/ssl/certs/ca-certificates.crt
database="postgresql+psycopg://demo:$canary@127.0.0.1:5432/demo"
for option in 'sslmode=disable' 'sslmode=require' 'sslmode=verify-full&hostaddr=127.0.0.2'; do
  expect_rejection "unsafe database option $option" "Configure verified database TLS" \
    -e COPILOT_DB_CA_FILE="$ca" -e DATABASE_URL="$database?$option"
done

# Exercise the real HTTP middleware with a valid local trust bundle and no DB.
container=$(docker run -d --network none -e APP_ENV=staging -e LLM_PROVIDER=fake \
  -e COPILOT_PUBLIC_ORIGIN=https://staging.example.com \
  -e COPILOT_DB_CA_FILE="$ca" \
  -e DATABASE_URL="$database?sslmode=verify-full" "$image")
timeout 60 docker exec -i "$container" python - <<'PY'
import json
import time
from http.client import HTTPConnection

def probe(method, path, origins=()):
    connection = HTTPConnection("127.0.0.1", 8000, timeout=4)
    try:
        connection.putrequest(method, path)
        for origin in origins:
            connection.putheader("Origin", origin)
        connection.putheader("Content-Length", "0")
        connection.endheaders()
        response = connection.getresponse()
        return response.status, json.loads(response.read(4096))
    finally:
        connection.close()

deadline = time.monotonic() + 35
while True:
    try:
        health = probe("GET", "/api/health")
        break
    except ConnectionRefusedError:
        if time.monotonic() >= deadline:
            raise SystemExit("Staging backend startup timed out") from None
        time.sleep(0.5)

if health[0] != 200 or probe("GET", "/api/ready") != (503, {"detail": "Database is not ready"}):
    raise SystemExit("Unexpected health status during database outage")
trusted = "https://staging.example.com"
for headers in ((), ("null",), ("https://other.example.com",), (trusted, trusted)):
    if probe("POST", "/api/projects", headers) != (403, {"detail": "Request origin is not allowed"}):
        raise SystemExit("Staging origin rejection failed")
# An empty request with the allowed origin must reach FastAPI body validation.
if probe("POST", "/api/projects", (trusted,))[0] != 422:
    raise SystemExit("Trusted origin did not reach request validation")
PY
logs=$(docker logs "$container" 2>&1)
[[ "$logs" != *"$canary"* ]] || exit 1
echo "Staging HTTP origin and outage checks passed"
