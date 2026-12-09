#!/usr/bin/env bash
# Linux permission and deployment rehearsal for NEXUS Intelligence.
#
# Run this inside a Linux container that has the Docker CLI, the Docker socket
# and this repository available. It creates a real Linux checkout under
# umask 077, builds the production Dockerfiles from it, tests the real runtime
# users (10001 for Python, 101 for Nginx), and rehearses the complete
# 0002_earthquakes -> 0008_storm_alert_intelligence deployment with a backup and
# two restore rehearsals.
#
# The disposable Compose project never uses production names, the production
# volume, the production port or a production environment file.
set -euo pipefail

SOURCE=""
WORK="${NEXUS_REHEARSAL_WORK:-/work}"
PROJECT="${NEXUS_REHEARSAL_PROJECT:-nexus-5h-linux}"
PORT="${NEXUS_REHEARSAL_PORT:-18091}"
START_SCHEMA="0002_earthquakes"
TARGET_SCHEMA="0008_storm_alert_intelligence"

usage() {
  cat <<'EOF'
Usage: rehearse_linux_deploy.sh --source <git-repository> [options]

  --source PATH    Git repository to clone (required)
  --work PATH      Working directory for checkout, logs and backups
  --project NAME   Disposable Compose project name
  --port PORT      Loopback port for the rehearsal web service
EOF
}

while (($#)); do
  case "$1" in
    --source) SOURCE="${2:?}"; shift 2 ;;
    --work) WORK="${2:?}"; shift 2 ;;
    --project) PROJECT="${2:?}"; shift 2 ;;
    --port) PORT="${2:?}"; shift 2 ;;
    --help|-h) usage; exit 0 ;;
    *) echo "ERROR: unknown option: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$SOURCE" ]]; then
  echo "ERROR: --source is required" >&2
  exit 2
fi
if [[ "$(uname -s)" != "Linux" ]]; then
  echo "ERROR: this rehearsal needs a Linux filesystem, not $(uname -s)" >&2
  exit 2
fi
command -v docker >/dev/null || { echo "ERROR: docker is missing" >&2; exit 2; }
command -v git >/dev/null || { echo "ERROR: git is missing" >&2; exit 2; }
command -v python3 >/dev/null || { echo "ERROR: python3 is missing" >&2; exit 2; }

CHECKOUT="$WORK/checkout"
RUN_DIR="$WORK/run"
BACKUPS="$WORK/backups"
ENV_FILE="$RUN_DIR/nexus.env"
COMPOSE_FILE="$RUN_DIR/compose.rehearsal.yaml"
WEB_TEST_CONTAINER=""
BACKEND_TEST_IMAGE="nexus-5h-linux-backend:permissions"
WEB_TEST_IMAGE="nexus-5h-linux-web:permissions"

compose() {
  docker compose --project-name "$PROJECT" --env-file "$ENV_FILE" \
    -f "$COMPOSE_FILE" "$@"
}

cleanup() {
  if [[ -n "$WEB_TEST_CONTAINER" ]]; then
    docker rm -f "$WEB_TEST_CONTAINER" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

# A restrictive umask reproduces the production clone. Every file that Git
# writes must be mode 0600 and every directory mode 0700.
umask 077
rm -rf "$CHECKOUT" "$RUN_DIR" "$BACKUPS"
mkdir -p "$RUN_DIR" "$BACKUPS"
echo "==> Stage: restrictive Linux checkout under umask 077"
git clone --no-hardlinks --quiet "$SOURCE" "$CHECKOUT"
cd "$CHECKOUT"
COMMIT="$(git rev-parse HEAD)"
echo "Checkout: $CHECKOUT"
echo "Commit: $COMMIT"
stat -c 'Mode: %a %n' backend/Dockerfile backend/alembic.ini scripts/deploy.sh

if find . -path ./.git -prune -o -type f -perm /077 -print -quit | grep -q .; then
  echo "ERROR: checkout has a file readable by group or other" >&2
  exit 1
fi
if find . -path ./.git -prune -o -type d -perm /077 -print -quit | grep -q .; then
  echo "ERROR: checkout has a directory traversable by group or other" >&2
  exit 1
fi
echo "RESULT checkout restricts every file to 0600 and every directory to 0700"

echo
echo "==> Stage: generated rehearsal configuration"
ADMIN_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
MIGRATOR_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
APP_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
cat >"$ENV_FILE" <<EOF
NEXUS_DB_ADMIN_PASSWORD=$ADMIN_PASSWORD
NEXUS_DB_MIGRATOR_PASSWORD=$MIGRATOR_PASSWORD
NEXUS_DB_APP_PASSWORD=$APP_PASSWORD
NEXUS_USGS_ENABLED=true
NEXUS_SKYLINE_ENABLED=true
NEXUS_AVIATION_WEATHER_ENABLED=true
NEXUS_STORM_ENABLED=true
NEXUS_STORM_NWS_ENABLED=true
NEXUS_STORM_OPEN_METEO_ENABLED=true
NEXUS_STORM_RASTER_ENABLED=true
NEXUS_STORM_ATMOSPHERE_ENABLED=true
NEXUS_AIRPORTS=KDCA,KIAD,KBWI,KATL
NEXUS_STORM_STATIONS=KDCA,KIAD,KBWI,KATL
NEXUS_STORM_ALERT_AREAS=DC,MD,VA,GA
NEXUS_COLLECTOR_TIMEOUT_SECONDS=8
EOF
chmod 600 "$ENV_FILE"

# The disposable stack keeps the production security settings. Only the web
# port and the database init mount change: this checkout lives in a Linux
# volume, so the base file's host path cannot resolve on the Docker host. The
# roles script is copied into the container and run explicitly below.
cat >"$COMPOSE_FILE" <<EOF
include:
  - path: $CHECKOUT/compose.yaml
services:
  db:
    volumes: !override
      - postgres:/var/lib/postgresql
  web:
    ports: !override
      - "127.0.0.1:$PORT:8080"
EOF
chmod 600 "$COMPOSE_FILE"

export NEXUS_COMPOSE_PROJECT="$PROJECT"
export NEXUS_ENV_FILE="$ENV_FILE"
export NEXUS_COMPOSE_FILE="$COMPOSE_FILE"
export NEXUS_PORT="$PORT"
export NEXUS_DB_VOLUME="${PROJECT}_postgres"
export NEXUS_BACKUP_DIR="$BACKUPS"
echo "Compose project: $PROJECT"
echo "Volume: $NEXUS_DB_VOLUME"
echo "Loopback port: $PORT"
echo "Backups: $BACKUPS"

echo
echo "==> Stage: build the production Dockerfiles from the restrictive checkout"
docker build --progress=plain \
  --build-arg NEXUS_GIT_COMMIT="$COMMIT" \
  --build-arg NEXUS_BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  -f backend/Dockerfile -t "$BACKEND_TEST_IMAGE" backend
docker build --progress=plain \
  --build-arg NEXUS_GIT_COMMIT="$COMMIT" \
  --build-arg NEXUS_BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  -f frontend/Dockerfile --target production -t "$WEB_TEST_IMAGE" frontend
echo "RESULT backend and web images built from mode-0600 sources"

echo
echo "==> Stage: Python runtime as UID 10001"
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges:true --user 10001:10001 \
  "$BACKEND_TEST_IMAGE" python -c \
  "import app.api, app.worker; print('RESULT Python imports app.api and app.worker as UID 10001')"
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges:true --user 10001:10001 \
  "$BACKEND_TEST_IMAGE" python -c \
  "from alembic.config import Config; cfg = Config('/app/alembic.ini'); print('RESULT alembic.ini script_location=' + str(cfg.get_main_option('script_location')))"
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges:true --user 10001:10001 \
  "$BACKEND_TEST_IMAGE" python -c \
  "import pathlib; files = sorted(pathlib.Path('/app/migrations/versions').glob('*.py')); print('RESULT migration directory readable, files=' + str(len(files)))"
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges:true --user 10001:10001 \
  "$BACKEND_TEST_IMAGE" python -c \
  "import importlib.metadata as m; print('RESULT uvicorn=' + m.version('uvicorn'))"

echo
echo "==> Stage: Nginx runtime as UID 101"
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges:true --user 101:101 \
  "$WEB_TEST_IMAGE" nginx -t
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges:true --user 101:101 \
  --entrypoint sh "$WEB_TEST_IMAGE" -c \
  'test -r /etc/nginx/conf.d/default.conf && test -r /usr/share/nginx/html/index.html && echo "RESULT nginx.conf and index.html readable as UID 101"'

WEB_TEST_CONTAINER="${PROJECT}-web-test-$$"
docker run -d --name "$WEB_TEST_CONTAINER" --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges:true \
  --add-host api:127.0.0.1 -p "127.0.0.1:$PORT:8080" "$WEB_TEST_IMAGE" >/dev/null
for _ in $(seq 1 30); do
  if wget -q -O /dev/null "http://127.0.0.1:$PORT/healthz" 2>/dev/null; then
    break
  fi
  sleep 1
done
wget -q -O "$RUN_DIR/index.html" "http://127.0.0.1:$PORT/"
grep -q 'id="root"' "$RUN_DIR/index.html"
ASSET="$(docker run --rm --user 101:101 --entrypoint sh "$WEB_TEST_IMAGE" \
  -c 'ls /usr/share/nginx/html/assets | head -1')"
wget -q -O /dev/null "http://127.0.0.1:$PORT/assets/$ASSET"
echo "RESULT Nginx started as UID 101 and served index.html and assets/$ASSET"
docker rm -f "$WEB_TEST_CONTAINER" >/dev/null
WEB_TEST_CONTAINER=""

echo
echo "==> Stage: disposable PostgreSQL at $START_SCHEMA"
compose up -d --wait db
compose cp infra/postgres/30-nexus-roles.sh db:/tmp/30-nexus-roles.sh
compose exec -T db bash /tmp/30-nexus-roles.sh
compose build api web
compose run --rm --no-deps migrate alembic upgrade "$START_SCHEMA"
compose run --rm --no-deps migrate alembic current
compose exec -T db psql -U nexus_admin -d nexus -v ON_ERROR_STOP=1 -c \
  "INSERT INTO nexus.worker_runs (job_name, scheduled_at) VALUES ('rehearsal-seed', now()), ('rehearsal-seed-2', now())"
# Preflight reads the published binding from the running web container. Start
# only web here: the API image expects the target schema, so it must not start
# before the deployment migration.
compose up -d --no-deps --wait web
echo "RESULT database prepared at $START_SCHEMA with seeded worker_runs"

echo
echo "==> Stage: preflight"
./scripts/preflight.sh --expect-commit "$COMMIT"

echo
echo "==> Stage: deploy 0002 -> 0008 through the release tooling"
./scripts/deploy.sh --yes --expect-commit "$COMMIT"

echo
echo "==> Stage: inspect finished deployment"
python3 - "$BACKUPS" <<'PY'
import json
import sys
from pathlib import Path

directory = Path(sys.argv[1])
record = json.loads((directory / "last-good.json").read_text(encoding="utf-8"))
print(f"RESULT deployment status={record['status']} version={record['version']}")
print(f"RESULT migration {record['from_migration']} -> {record['target_migration']}")
print(f"RESULT previous images {record['previous_images']}")
print(f"RESULT recovery actions {record['recovery']['actions']}")
for stage in record["stages"]:
    print(f"RESULT stage {stage['name']}={stage['status']} ({stage['duration_seconds']}s)")
print(f"RESULT deployment log {directory / record['log']}")
print(f"RESULT pre-deploy backup {directory / record['backup']}")
PY

echo
echo "==> Stage: containers and security restrictions"
for service in api worker web; do
  container="$(compose ps -q "$service")"
  docker inspect --format \
    "RESULT container {{.Name}} user={{.Config.User}} read_only={{.HostConfig.ReadonlyRootfs}} cap_drop={{.HostConfig.CapDrop}} security_opt={{.HostConfig.SecurityOpt}}" \
    "$container"
done
if compose config --quiet; then
  echo "RESULT compose rendering remains valid"
fi

echo
echo "==> Stage: post-upgrade backup"
./scripts/backup.sh

echo
echo "==> Stage: repeat deployment at $TARGET_SCHEMA"
./scripts/deploy.sh --yes --expect-commit "$COMMIT"

echo
echo "==> Stage: restore rehearsals"
python3 - "$BACKUPS" <<'PY' >"$RUN_DIR/restore-paths.txt"
import json
import sys
from pathlib import Path

directory = Path(sys.argv[1])
latest = json.loads((directory / "latest-backup.json").read_text(encoding="utf-8"))
records = sorted(directory.glob("deploy-*.json"))
if len(records) < 2:
    raise SystemExit("expected two deployment records")
first = json.loads(records[0].read_text(encoding="utf-8"))
print(directory / first["backup"])
print(directory / latest["dump"])
PY
mapfile -t ARCHIVES <"$RUN_DIR/restore-paths.txt"
python3 scripts/rehearse_restore.py "${ARCHIVES[0]}" \
  --expect-migration "$START_SCHEMA"
python3 scripts/rehearse_restore.py "${ARCHIVES[1]}" \
  --expect-migration "$TARGET_SCHEMA" \
  --expect-count nexus.worker_runs=2

echo
echo "==> Stage: cleanup"
compose down --remove-orphans
docker volume rm "${PROJECT}_postgres" >/dev/null
echo "RESULT disposable stack and volume removed"
echo "RESULT rehearsal complete"
