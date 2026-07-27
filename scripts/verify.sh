#!/usr/bin/env bash
set -euo pipefail

mode="local"
dry_run=0
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
max_chunk_bytes=512000
backend_verify_image=""
frontend_verify_image=""
frontend_verify_container=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode)
      mode="${2:?--mode requires local or hostinger}"
      shift 2
      ;;
    --dry-run)
      dry_run=1
      shift
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ "${mode}" != "local" && "${mode}" != "hostinger" ]]; then
  echo "--mode must be local or hostinger" >&2
  exit 2
fi

run_stage() {
  local name="$1"
  shift
  echo "T09_VERIFY_STAGE=${name}"
  if [[ "${dry_run}" == "0" ]]; then
    "$@"
  fi
}

cleanup_verify_resources() {
  if [[ -n "${frontend_verify_container}" ]]; then
    docker rm -f "${frontend_verify_container}" >/dev/null 2>&1 || true
  fi
  if [[ -n "${backend_verify_image}" ]]; then
    docker image rm "${backend_verify_image}" >/dev/null 2>&1 || true
  fi
  if [[ -n "${frontend_verify_image}" ]]; then
    docker image rm "${frontend_verify_image}" >/dev/null 2>&1 || true
  fi
}

backend_run() {
  if [[ "${mode}" == "hostinger" ]]; then
    docker run --rm \
      -v "${project_root}:/workspace:ro" \
      -w /workspace/backend \
      -e UV_PROJECT_ENVIRONMENT=/app/.venv \
      -e UV_NO_SYNC=1 \
      -e PYTHONDONTWRITEBYTECODE=1 \
      -e COVERAGE_FILE=/tmp/.coverage \
      -e RUFF_CACHE_DIR=/tmp/ruff-cache \
      -e MYPY_CACHE_DIR=/tmp/mypy-cache \
      "${backend_verify_image}" "$@"
  else
    "$@"
  fi
}

frontend_run() {
  if [[ "${mode}" == "hostinger" ]]; then
    docker exec "${frontend_verify_container}" "$@"
  else
    "$@"
  fi
}

check_chunks() {
  local file size
  if [[ "${mode}" == "hostinger" ]]; then
    frontend_run bash -euc '
      find /app/dist/assets -type f -name "*.js" -print0 |
        while IFS= read -r -d "" file; do
          size="$(wc -c <"${file}")"
          if [ "${size}" -gt 512000 ]; then
            echo "JavaScript chunk exceeds 500 KiB: ${file}" >&2
            exit 1
          fi
        done
    '
    return
  fi
  while IFS= read -r -d '' file; do
    size="$(wc -c <"${file}")"
    if (( size > max_chunk_bytes )); then
      echo "JavaScript chunk exceeds 500 KiB: ${file}" >&2
      return 1
    fi
  done < <(find "${project_root}/frontend/dist/assets" -type f -name '*.js' -print0)
}

governance_check() {
  local candidate validator="" validator_relative
  # The validator's stable content avoids relying on its legacy Chinese filename.
  for candidate in "${project_root}"/scripts/*.ps1; do
    [[ "${candidate##*/}" == "verify.ps1" ]] && continue
    if grep -q -F "task-registry.yaml" "${candidate}" &&
      grep -q -F "status_history" "${candidate}"; then
      validator="${candidate}"
      break
    fi
  done
  [[ -n "${validator}" ]]
  if [[ "${mode}" == "hostinger" ]]; then
    validator_relative="${validator#"${project_root}/"}"
    docker run --rm \
      -v "${project_root}:/workspace:ro" \
      -w /workspace \
      mcr.microsoft.com/powershell:7.5-ubuntu-22.04 \
      pwsh -NoProfile \
      -File "/workspace/${validator_relative}" \
      -ProjectRoot /workspace
  else
    powershell.exe -NoProfile -ExecutionPolicy Bypass \
      -File "${validator}" -ProjectRoot "${project_root}"
  fi
}

compose_check() {
  docker compose --env-file "${project_root}/.env.example" config --quiet
  GIT_SHA="$(git -C "${project_root}" rev-parse HEAD)" \
    docker compose -f "${project_root}/compose.staging.yaml" config --quiet
}

if [[ "${mode}" == "hostinger" && "${dry_run}" == "0" ]]; then
  verify_id="$(git -C "${project_root}" rev-parse --short=12 HEAD)"
  backend_verify_image="guangxu-t09-verify-backend:${verify_id}"
  frontend_verify_image="guangxu-t09-verify-frontend:${verify_id}"
  frontend_verify_container="guangxu-t09-verify-frontend-${verify_id}"
  cleanup_verify_resources
  trap cleanup_verify_resources EXIT
  docker build --target test -t "${backend_verify_image}" "${project_root}/backend"
  docker build -t "${frontend_verify_image}" "${project_root}/frontend"
  docker create --name "${frontend_verify_container}" \
    "${frontend_verify_image}" sleep infinity >/dev/null
  docker start "${frontend_verify_container}" >/dev/null
fi

cd "${project_root}/backend"
# Command contracts: uv lock --check; ruff check; mypy app
run_stage BACKEND_LOCK backend_run uv lock --check
run_stage BACKEND_RUFF backend_run uv run ruff check app tests
run_stage BACKEND_MYPY backend_run uv run mypy app
run_stage BACKEND_TESTS backend_run uv run pytest \
  --cov=app/modules/accounts \
  --cov=app/modules/audit \
  --cov=app/modules/storage \
  --cov=app/modules/catalog \
  --cov=app/modules/imports \
  --cov=app/modules/production \
  --cov-branch \
  --cov-report=term-missing \
  --cov-fail-under=90

cd "${project_root}/frontend"
# Command contracts: npm ci --no-audit; npm audit --offline --audit-level=high;
# npm test; npm run lint; npm run build.
run_stage FRONTEND_INSTALL frontend_run npm ci --no-audit
run_stage FRONTEND_AUDIT frontend_run npm audit --offline --audit-level=high
run_stage FRONTEND_TESTS frontend_run npm test -- --run
run_stage FRONTEND_LINT frontend_run npm run lint
run_stage FRONTEND_BUILD frontend_run npm run build
run_stage FRONTEND_CHUNK_BUDGET check_chunks

cd "${project_root}"
# Command contracts: docker compose; git diff --check
run_stage ALEMBIC_HEADS backend_run uv run alembic heads
run_stage ALEMBIC_OFFLINE_SQL backend_run sh -c 'uv run alembic upgrade head --sql >/dev/null'
run_stage COMPOSE_CONFIG compose_check
run_stage GOVERNANCE governance_check
run_stage SECRET_SCAN sh -c \
  '! git grep -n -I -E "BEGIN (RSA|OPENSSH|EC) PRIVATE KEY|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}"'
run_stage DIFF_CHECK git diff --check

if [[ "${mode}" == "local" ]]; then
  echo "T09_VERIFY_SKIP_CLASSIFIED=Hostinger Linux/PostgreSQL/MinIO/Chromium scopes require hostinger mode; SKIP is never counted as PASS."
fi
cleanup_verify_resources
trap - EXIT
echo "T09_VERIFY_PASS mode=${mode} dry-run=${dry_run}"
