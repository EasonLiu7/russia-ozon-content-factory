#!/usr/bin/env bash
set -euo pipefail

project_name="ozon-t08-storage-e2e"
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
compose_file="${project_root}/compose.storage-e2e.yaml"
backend_image="ozon-content-factory-backend:t08-storage-e2e"
frontend_image="ozon-content-factory-frontend:t08-storage-e2e"
cleanup_complete=0

cleanup() {
  if [[ "${cleanup_complete}" == "1" ]]; then
    return
  fi
  docker compose --project-name "${project_name}" --file "${compose_file}" \
    down --volumes --remove-orphans >/dev/null 2>&1 || true
  docker image rm --force "${backend_image}" "${frontend_image}" >/dev/null 2>&1 || true
  unset STORAGE_E2E_MINIO_USER STORAGE_E2E_MINIO_PASSWORD STORAGE_E2E_CONTROL_TOKEN
  unset STORAGE_E2E_BACKEND_IMAGE STORAGE_E2E_FRONTEND_IMAGE
  cleanup_complete=1
}
trap cleanup EXIT

command -v docker >/dev/null
command -v openssl >/dev/null
docker compose version >/dev/null
for port in 18080 18081 19000; do
  if ss -ltnH "sport = :${port}" | grep -q .; then
    echo "T08 storage gate requires unused loopback ports" >&2
    exit 1
  fi
done

export STORAGE_E2E_MINIO_USER="e2e$(openssl rand -hex 8)"
export STORAGE_E2E_MINIO_PASSWORD="$(openssl rand -base64 32 | tr '/+' 'BA')"
export STORAGE_E2E_CONTROL_TOKEN="$(openssl rand -base64 32 | tr '/+' 'BA')"
export STORAGE_E2E_BACKEND_IMAGE="${backend_image}"
export STORAGE_E2E_FRONTEND_IMAGE="${frontend_image}"

echo "T08_STORAGE_E2E_STAGE_CONFIG"
docker compose --project-name "${project_name}" --file "${compose_file}" \
  config --quiet >/dev/null
echo "T08_STORAGE_E2E_STAGE_UP"
docker compose --project-name "${project_name}" --file "${compose_file}" \
  up --detach --build --wait --quiet-pull >/dev/null
echo "T08_STORAGE_E2E_STAGE_CONTRACT"
docker compose --project-name "${project_name}" --file "${compose_file}" \
  run --rm backend \
  uv run pytest \
  /app/tests/storage_e2e/test_minio_bootstrap.py \
  /app/tests/test_storage_e2e_compose_contract.py \
  -q >/dev/null

echo "T08_STORAGE_E2E_STAGE_BROWSER"
docker run --rm --network host \
  --env STORAGE_E2E_CONTROL_TOKEN \
  --mount "type=tmpfs,destination=/app/test-results" \
  --workdir /app \
  "${frontend_image}" \
  sh -lc 'test "$(node -p "require(\"@playwright/test/package.json\").version")" = "1.62.0" &&
    npm exec -- playwright install --with-deps chromium >/dev/null 2>&1 &&
    npm run test:e2e:storage' >/dev/null

echo "T08_STORAGE_E2E_STAGE_CLEANUP"
cleanup

echo "T08_STORAGE_E2E_STAGE_RESIDUALS"
test -z "$(docker ps --all --quiet --filter "label=com.docker.compose.project=${project_name}")"
test -z "$(docker network ls --quiet --filter "label=com.docker.compose.project=${project_name}")"
test -z "$(docker volume ls --quiet --filter "label=com.docker.compose.project=${project_name}")"
if docker image inspect "${backend_image}" >/dev/null 2>&1; then
  exit 1
fi
if docker image inspect "${frontend_image}" >/dev/null 2>&1; then
  exit 1
fi

echo "T08_STORAGE_E2E_PASS"
