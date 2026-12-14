#!/usr/bin/env bash
# Local synthetic data only. No mounts, published ports or external database URLs.
set -euo pipefail
image=${1:?Provide the built backend image}
[[ "$image" != -* ]] || exit 2
source_id=''
target_id=''
cleanup() {
  if [[ -n "$target_id" ]]; then docker rm -fv "$target_id" >/dev/null; fi
  if [[ -n "$source_id" ]]; then docker rm -fv "$source_id" >/dev/null; fi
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
SECONDS=0
docker exec "$source_id" cat /tmp/demo.dump |
  docker exec -i "$target_id" pg_restore -U postgres --exit-on-error --single-transaction -d restore_test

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
echo "Restore verified in ${SECONDS}s including backend checks. Source revision 4, restored revision 3."
