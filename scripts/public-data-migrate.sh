#!/usr/bin/env bash
set -euo pipefail

readonly project_name="guangxu-erp-p0-s02"
readonly app_root="/opt/guangxu-erp/public"
readonly env_file="/etc/guangxu-erp/public.env"
readonly source_root="/var/backups/guangxu-erp/p0-s01-staging"

source_backup=""
confirmed_empty=0

usage() {
  echo "Usage: public-data-migrate.sh --source-backup PATH --confirm-empty-target"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --source-backup) source_backup="${2:?missing source backup}"; shift 2 ;;
    --confirm-empty-target) confirmed_empty=1; shift ;;
    *) usage; exit 2 ;;
  esac
done

[[ "${confirmed_empty}" == "1" ]] || {
  echo "--confirm-empty-target is required." >&2
  exit 2
}
resolved_source="$(realpath -e "${source_backup}")"
[[ "${resolved_source}" == "${source_root}"/t09-backup-* ]] || {
  echo "Source backup is outside the approved backup root." >&2
  exit 2
}
manifest="${resolved_source}/manifest.json"
[[ -f "${manifest}" && -f "${resolved_source}/postgres.dump" &&
   -f "${resolved_source}/minio-data.tar.gz" ]] || {
  echo "Source backup is incomplete." >&2
  exit 1
}
[[ -f "${app_root}/compose.public.yaml" && -f "${env_file}" ]] || {
  echo "Public deployment files are unavailable." >&2
  exit 1
}

cd "${app_root}"
set -a
# shellcheck disable=SC1090
source "${env_file}"
set +a
: "${GIT_SHA:?set fixed GIT_SHA in ${env_file}}"

compose() {
  docker compose \
    --project-name "${project_name}" \
    --env-file "${env_file}" \
    --file compose.public.yaml \
    "$@"
}

python3 - "${manifest}" "${resolved_source}" <<'PY'
import hashlib
import json
import pathlib
import sys

manifest = json.load(open(sys.argv[1], encoding="utf-8"))
root = pathlib.Path(sys.argv[2])
if manifest.get("status") != "complete":
    raise SystemExit("backup manifest is not complete")
for section in ("postgres", "minio"):
    metadata = manifest[section]
    digest = hashlib.sha256((root / metadata["filename"]).read_bytes()).hexdigest()
    if digest != metadata["sha256"]:
        raise SystemExit(f"{section} backup digest mismatch")
PY

compose up -d secrets-init postgres redis
for attempt in $(seq 1 30); do
  if compose exec -T postgres pg_isready \
    --username guangxu \
    --dbname guangxu_public >/dev/null 2>&1; then
    break
  fi
  if [[ "${attempt}" == "30" ]]; then
    echo "Target PostgreSQL did not become ready." >&2
    exit 1
  fi
  sleep 1
done
table_count="$(compose exec -T postgres psql \
  --username guangxu \
  --dbname guangxu_public \
  --tuples-only \
  --no-align \
  --command "SELECT count(*) FROM pg_tables WHERE schemaname='public'")"
[[ "${table_count}" == "0" ]] || {
  echo "Target database is not empty; refusing to overwrite it." >&2
  exit 1
}

compose exec -T postgres pg_restore \
  --username guangxu \
  --dbname guangxu_public \
  --no-owner \
  --no-privileges <"${resolved_source}/postgres.dump"

docker volume create "${project_name}_minio-data" >/dev/null
docker run --rm \
  --volume "${project_name}_minio-data:/data" \
  --volume "${resolved_source}:/backup:ro" \
  alpine:3.22.1 \
  tar -C /data -xzf /backup/minio-data.tar.gz

compose up -d --wait minio
compose run --rm minio-init
compose exec -T minio sh -euc '
  user="$(cat /run/runtime/minio_user)"
  password="$(cat /run/runtime/minio_password)"
  mc alias set migration http://127.0.0.1:9000 "${user}" "${password}" >/dev/null
  mc mirror --overwrite \
    migration/guangxu-erp-p0-s01-staging \
    migration/guangxu-erp-p0-s02
'

compose run --rm migrate
compose up -d --remove-orphans

alembic_head="$(compose exec -T postgres psql \
  --username guangxu \
  --dbname guangxu_public \
  --tuples-only \
  --no-align \
  --command "SELECT version_num FROM alembic_version")"
[[ "${alembic_head}" == "0010_billing_resource_contracts" ]] || {
  echo "Unexpected migration head: ${alembic_head}" >&2
  exit 1
}

echo "PUBLIC_DATA_MIGRATION_PASS source=$(basename "${resolved_source}") head=${alembic_head}"
