#!/usr/bin/env bash
# Runs only against a fresh, exact-name PostgreSQL 16 verification container on the approved VPS.
set -euo pipefail

vps_host="${T07_VERIFY_VPS_HOST:?set T07_VERIFY_VPS_HOST to the approved SSH target}"
ssh_key="${T07_VERIFY_SSH_KEY:?set T07_VERIFY_SSH_KEY to the approved private-key path}"
repository_root="$(cd "$(dirname "$0")/.." && pwd)"
run_id="$(openssl rand -hex 6)"
project="ozon-t07-verify-${run_id}"
remote_dir="/tmp/${project}"
database_name="ozon_t07_verify_${run_id}"
database_user="ozon_verify_${run_id}"
test_runner_image="${project}-test-runner:verify"
temporary_root="$(mktemp -d)"
archive_path="${temporary_root}/source.tar"
environment_path="${temporary_root}/verify.env"
compose_path="${temporary_root}/compose.yaml"
cleanup_required=0

cleanup() {
  local exit_code="$?"
  rm -rf -- "$temporary_root"
  if [[ "$cleanup_required" == "1" ]]; then
    ssh -i "$ssh_key" -o BatchMode=yes -o ConnectTimeout=20 "$vps_host" \
      "test '${remote_dir}' = '/tmp/${project}' && cd '${remote_dir}' && docker compose --env-file verify.env -p '${project}' -f compose.yaml down --volumes --remove-orphans --rmi local" \
      >/dev/null 2>&1 || exit_code=1
    ssh -i "$ssh_key" -o BatchMode=yes -o ConnectTimeout=20 "$vps_host" \
      "if docker image inspect '${test_runner_image}' >/dev/null 2>&1; then docker image rm --force '${test_runner_image}' >/dev/null; fi" \
      >/dev/null 2>&1 || exit_code=1
    ssh -i "$ssh_key" -o BatchMode=yes -o ConnectTimeout=20 "$vps_host" \
      "test -z \"\$(docker ps -aq --filter 'label=com.docker.compose.project=${project}')\" && test -z \"\$(docker network ls -q --filter 'label=com.docker.compose.project=${project}')\" && ! docker image inspect '${test_runner_image}' >/dev/null 2>&1 && rm -rf -- '${remote_dir}' && test ! -e '${remote_dir}'" \
      >/dev/null 2>&1 || exit_code=1
  fi
  exit "$exit_code"
}
trap cleanup EXIT

case "$remote_dir:$project:$database_name" in
  "/tmp/ozon-t07-verify-"[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]:"ozon-t07-verify-"[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]:"ozon_t07_verify_"[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]) ;;
  *) echo "T07 isolation guard rejected generated target" >&2; exit 2 ;;
esac

postgres_password="$(openssl rand -hex 24)"
cat >"$environment_path" <<EOF
POSTGRES_DB=${database_name}
POSTGRES_USER=${database_user}
POSTGRES_PASSWORD=${postgres_password}
MIGRATION_TEST_DATABASE_URL=postgresql+psycopg://${database_user}:${postgres_password}@postgres:5432/${database_name}
MIGRATION_TEST_DATABASE_IDENTITY=${database_name}:${database_user}
ALLOW_DESTRUCTIVE_POSTGRES_TESTS=1
DATABASE_URL=postgresql+psycopg://${database_user}:${postgres_password}@postgres:5432/${database_name}
APP_ENV=test
APP_ORIGIN=http://127.0.0.1:5173
SESSION_COOKIE_SECURE=false
TEST_RUNNER_IMAGE=${test_runner_image}
EOF

cat >"$compose_path" <<'EOF'
services:
  postgres:
    image: postgres:16.9-alpine
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    tmpfs:
      - /var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $$POSTGRES_USER -d $$POSTGRES_DB"]
      interval: 3s
      timeout: 3s
      retries: 30
    networks: [verification]
  test-runner:
    image: ${TEST_RUNNER_IMAGE}
    build:
      context: ./backend
      target: test
    env_file: verify.env
    depends_on:
      postgres:
        condition: service_healthy
    networks: [verification]
    profiles: [tools]
networks:
  verification:
    internal: true
EOF

pushd "$repository_root" >/dev/null
git diff --check
git archive --format=tar --output="$archive_path" HEAD backend
while IFS= read -r archive_entry; do
  case "$archive_entry" in
    backend/*) ;;
    *) echo "T07 archive guard rejected non-backend path" >&2; exit 3 ;;
  esac
  case "$archive_entry" in
    /*|../*|*'/../'*|.env|*/.env|*/.env.*|*.pem|*.key|*private_key*|*cookie*)
      echo "T07 archive guard rejected sensitive path" >&2; exit 3 ;;
  esac
done < <(tar -tf "$archive_path")
popd >/dev/null

ssh -i "$ssh_key" -o BatchMode=yes -o ConnectTimeout=20 "$vps_host" \
  "test ! -e '${remote_dir}' && install -d -m 700 '${remote_dir}'"
cleanup_required=1
scp -i "$ssh_key" -o BatchMode=yes -o ConnectTimeout=20 "$archive_path" "$environment_path" "$compose_path" \
  "${vps_host}:${remote_dir}/"
ssh -i "$ssh_key" -o BatchMode=yes -o ConnectTimeout=20 "$vps_host" \
  "cd '${remote_dir}' && chmod 600 verify.env && tar -xf source.tar && rm -f source.tar && docker compose --env-file verify.env -p '${project}' -f compose.yaml config --quiet"
ssh -i "$ssh_key" -o BatchMode=yes -o ConnectTimeout=20 "$vps_host" \
  "cd '${remote_dir}' && docker compose --env-file verify.env -p '${project}' -f compose.yaml up -d --build --wait postgres"
ssh -i "$ssh_key" -o BatchMode=yes -o ConnectTimeout=20 "$vps_host" \
  "cd '${remote_dir}' && docker compose --env-file verify.env -p '${project}' -f compose.yaml run --rm test-runner uv run pytest -q -p no:cacheprovider tests/production/test_production_postgresql.py tests/migrations/test_sku_production_config_migration.py"
ssh -i "$ssh_key" -o BatchMode=yes -o ConnectTimeout=20 "$vps_host" \
  "cd '${remote_dir}' && docker compose --env-file verify.env -p '${project}' -f compose.yaml exec -T postgres postgres --version"
echo "T07_POSTGRESQL_VERIFICATION_PASSED"
