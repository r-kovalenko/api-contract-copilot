#!/usr/bin/env bash
# Local synthetic data only. No mounts, published ports or external database URLs.
set -euo pipefail
image=${1:?Provide the built backend image}
[[ "$image" != -* ]] || exit 2
image=$(docker image inspect --format '{{.Id}}' "$image")
[[ "$image" =~ ^sha256:[0-9a-f]{64}$ ]] || exit 1
source_id=''
target_id=''
api_id=''
cleanup() {
  local result=0 id
  for id in "$api_id" "$target_id" "$source_id"; do
    if [[ -n "$id" ]]; then docker rm -fv "$id" >/dev/null || result=1; fi
  done
  return "$result"
}
trap cleanup EXIT

export POSTGRES_PASSWORD
POSTGRES_PASSWORD=$(openssl rand -hex 24)
start_db() {
  docker run --rm -d --network none -e POSTGRES_PASSWORD -e POSTGRES_DB=restore_test pgvector/pgvector:pg17
}
wait_db() {
  for _ in {1..45}; do
    if docker exec "$1" pg_isready -q -h 127.0.0.1 -U postgres -d restore_test; then return; fi
    sleep 1
  done
  echo "Disposable database did not start" >&2
  exit 1
}
backend() {
  local database=$1
  shift
  docker run --rm -i --network "container:$database" -e PGHOST=127.0.0.1 \
    -e POSTGRES_USER=postgres -e POSTGRES_DB=restore_test -e POSTGRES_PASSWORD \
    -e APP_ENV=local -e LLM_PROVIDER=fake "$image" "$@"
}

source_id=$(start_db)
target_id=$(start_db)
wait_db "$source_id"
wait_db "$target_id"
backend "$source_id" python -m alembic upgrade head </dev/null
docker exec -i "$source_id" psql -X -v ON_ERROR_STOP=1 -U postgres -d restore_test <<'SQL'
BEGIN;
INSERT INTO projects (id, name) VALUES ('11111111-1111-4111-8111-111111111111', 'Recovery demo');
INSERT INTO sessions (id, project_id, title)
SELECT '22222222-2222-4222-8222-222222222222', id, 'Review' FROM projects;
INSERT INTO workflow_states (session_id, project_id, status, revision, reason)
SELECT id, project_id, 'waiting_for_user', 3, 'Review required' FROM sessions;
COMMIT;
SQL

# Keep the archive inside the disposable source. Advance the source after the snapshot.
docker exec "$source_id" pg_dump -U postgres -Fc -f /tmp/demo.dump restore_test
docker exec "$source_id" psql -X -v ON_ERROR_STOP=1 -U postgres -d restore_test \
  -c "UPDATE workflow_states SET revision=4, status='completed'"
restore_archive() {
  docker exec "$source_id" cat /tmp/demo.dump |
    docker exec -i "$target_id" pg_restore -U postgres --exit-on-error --single-transaction -d restore_test
}
target_sql() {
  docker exec "$target_id" psql -XAt -v ON_ERROR_STOP=1 -U postgres -d restore_test -c "$1"
}

# Force a late table conflict on the disposable target before timing the clean restore.
target_sql 'CREATE TABLE public.workflow_states (marker integer);
            INSERT INTO public.workflow_states VALUES (42)'
if failure=$(restore_archive 2>&1); then
  echo "Restore unexpectedly replaced an existing table" >&2
  exit 1
fi
if [[ $failure != *'relation "workflow_states" already exists'* ]]; then
  echo "Restore failed before the expected table conflict" >&2
  exit 1
fi
state=$(target_sql "SELECT to_regclass('public.projects') IS NULL,
                          to_regclass('public.sessions') IS NULL,
                          array_agg(marker) FROM public.workflow_states")
[[ $state == 't|t|{42}' ]] || { echo "Failed restore left partial changes" >&2; exit 1; }
target_sql 'DROP TABLE public.workflow_states'
echo "Conflicting restore rolled back and preserved the original marker."

SECONDS=0
restore_archive

# Do not migrate the destination. It must be ready as restored.
backend "$target_id" python - <<'PY'
from sqlalchemy import text
from app.db.session import get_engine
from app.db.readiness import database_ready

engine = get_engine()
if not database_ready(engine):
    raise SystemExit("Restored schema or pgvector is not ready")
with engine.connect() as connection:
    rows = connection.execute(text("""
        SELECT p.name, s.title, w.status, w.revision, w.reason
        FROM projects p JOIN sessions s ON s.project_id = p.id
        JOIN workflow_states w ON w.session_id = s.id AND w.project_id = p.id
    """)).all()
    if rows != [("Recovery demo", "Review", "waiting_for_user", 3, "Review required")]:
        raise SystemExit("Restored workflow differs from the backup")
PY
revision=$(docker exec "$source_id" psql -XAt -U postgres -d restore_test -c 'SELECT revision FROM workflow_states')
[[ "$revision" == 4 ]]
restore_seconds=$SECONDS
echo "Restore verified in ${restore_seconds}s including backend checks. Source revision 4, restored revision 3."

# Commit through the application connection, then verify from a new process.
backend "$target_id" python - <<'PY'
from sqlalchemy import text
from app.db.session import get_engine

with get_engine().begin() as connection:
    connection.execute(text("""
        INSERT INTO sessions (id, project_id, title)
        VALUES (:session, :project, :title)
    """), {
        "session": "33333333-3333-4333-8333-333333333333",
        "project": "11111111-1111-4111-8111-111111111111",
        "title": "Post-restore review",
    })
PY
session_state() {
  docker exec "$1" psql -XAt -v ON_ERROR_STOP=1 -U postgres -d restore_test -c "
    SELECT count(*), count(*) FILTER (
      WHERE id = '33333333-3333-4333-8333-333333333333'
        AND project_id = '11111111-1111-4111-8111-111111111111'
        AND title = 'Post-restore review'
    ) FROM sessions"
}
[[ $(session_state "$target_id") == '2|1' ]] || { echo "Restored write missing" >&2; exit 1; }
[[ $(session_state "$source_id") == '1|0' ]] || { echo "Source sessions changed" >&2; exit 1; }
echo "Committed session verified only on the restored database."

# Exercise configuration rollback against the newer source, never the restored copy.
check_rollout() {
  local database=$1 expected=$2
  api_id=$(docker run -d --network "container:$source_id" -e PGHOST=127.0.0.1 \
    -e POSTGRES_USER=postgres -e POSTGRES_DB="$database" -e POSTGRES_PASSWORD \
    -e APP_ENV=local -e LLM_PROVIDER=fake "$image")
  docker exec -i "$api_id" python - "$expected" <<'PY'
import json
import sys
import time
from http.client import HTTPConnection


def probe(path):
    connection = HTTPConnection("127.0.0.1", 8000, timeout=4)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, json.loads(response.read(4096))
    finally:
        connection.close()


deadline = time.monotonic() + 40
while True:
    try:
        health = probe("/api/health")
        break
    except ConnectionRefusedError:
        if time.monotonic() >= deadline:
            raise SystemExit("Backend startup timed out") from None
        time.sleep(0.5)

if health != (200, {"status": "ok", "service": "api-contract-copilot"}):
    raise SystemExit("Unexpected liveness response")
expected = int(sys.argv[1])
body = {
    200: {"status": "ready", "service": "api-contract-copilot"},
    503: {"detail": "Database is not ready"},
}[expected]
if probe("/api/ready") != (expected, body):
    raise SystemExit("Unexpected readiness response")
if expected == 200:
    status, project = probe("/api/projects/11111111-1111-4111-8111-111111111111")
    if status != 200 or project.get("name") != "Recovery demo":
        raise SystemExit("Recovered API cannot read the synthetic project")
print(f"Liveness 200, readiness {expected}")
PY
  docker rm -fv "$api_id" >/dev/null
  api_id=''
}

check_rollout restore_test 200
check_rollout missing_test 503
rollback_start=$SECONDS
check_rollout restore_test 200
rollback_seconds=$((SECONDS - rollback_start))
state=$(docker exec "$source_id" psql -XAt -U postgres -d restore_test \
  -c 'SELECT revision, status FROM workflow_states')
[[ "$state" == '4|completed' ]]
echo "Configuration rollback verified. Source workflow remains completed at revision 4."

# A reachable database can still be incompatible. Never rewind either dataset.
docker exec "$source_id" createdb -U postgres schema_test
migrate_schema() {
  backend "$source_id" env POSTGRES_DB=schema_test python - "$1" <<'PY'
import sys
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from app.db.session import get_engine

config = Config("alembic.ini")
head = ScriptDirectory.from_config(config).get_revision("head")
revision = head.down_revision if sys.argv[1] == "previous" else head.revision
if not isinstance(revision, str):
    raise SystemExit("Expected a single migration revision")
engine = get_engine()
if engine.url.database != "schema_test":
    raise SystemExit("Unexpected schema drill database")
command.upgrade(config, revision)
with engine.connect() as connection:
    if MigrationContext.configure(connection).get_current_heads() != (revision,):
        raise SystemExit("Schema drill migration did not reach the requested revision")
PY
}
migrate_schema previous
docker exec "$source_id" psql -X -v ON_ERROR_STOP=1 -U postgres -d schema_test \
  -c "INSERT INTO projects (id, name) VALUES ('11111111-1111-4111-8111-111111111111', 'Recovery demo')"
check_rollout schema_test 503
schema_start=$SECONDS
migrate_schema head
check_rollout schema_test 200
schema_seconds=$((SECONDS - schema_start))
echo "Previous schema rejected. Forward migration restored readiness and project access."

if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
  {
    echo "## Local recovery rehearsal (synthetic data)"
    echo "| Verified operation | Seconds |"
    echo "| --- | ---: |"
    printf '| Restore through backend verification | %d |\n' "$restore_seconds"
    printf '| Configuration rollback after 503 | %d |\n' "$rollback_seconds"
    printf '| Forward migration through readiness | %d |\n' "$schema_seconds"
  } >> "$GITHUB_STEP_SUMMARY"
fi
