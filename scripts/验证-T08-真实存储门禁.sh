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
  local cleanup_status=0
  docker compose --project-name "${project_name}" --file "${compose_file}" \
    down --volumes --remove-orphans >/dev/null 2>&1 || cleanup_status=1
  for image in "${backend_image}" "${frontend_image}"; do
    if docker image inspect "${image}" >/dev/null 2>&1; then
      docker image rm --force "${image}" >/dev/null 2>&1 || cleanup_status=1
    fi
  done
  unset STORAGE_E2E_MINIO_USER STORAGE_E2E_MINIO_PASSWORD STORAGE_E2E_CONTROL_TOKEN
  unset STORAGE_E2E_BACKEND_IMAGE STORAGE_E2E_FRONTEND_IMAGE
  cleanup_complete=1
  return "${cleanup_status}"
}

assert_no_residuals() {
  local residual_status=0
  local containers networks volumes
  containers="$(docker ps --all --quiet --filter "label=com.docker.compose.project=${project_name}")" \
    || residual_status=1
  networks="$(docker network ls --quiet --filter "label=com.docker.compose.project=${project_name}")" \
    || residual_status=1
  volumes="$(docker volume ls --quiet --filter "label=com.docker.compose.project=${project_name}")" \
    || residual_status=1
  [[ -z "${containers:-}" ]] || residual_status=1
  [[ -z "${networks:-}" ]] || residual_status=1
  [[ -z "${volumes:-}" ]] || residual_status=1
  for image in "${backend_image}" "${frontend_image}"; do
    if docker image inspect "${image}" >/dev/null 2>&1; then
      residual_status=1
    fi
  done
  return "${residual_status}"
}

finalize() {
  local main_status=$?
  local cleanup_status=0
  local residual_status=0
  local final_status="${main_status}"
  trap - EXIT
  set +e
  echo "T08_STORAGE_E2E_STAGE_CLEANUP"
  cleanup || cleanup_status=$?
  echo "T08_STORAGE_E2E_STAGE_RESIDUALS"
  assert_no_residuals || residual_status=$?
  if [[ "${final_status}" == "0" && ( "${cleanup_status}" != "0" || "${residual_status}" != "0" ) ]]; then
    final_status=1
  fi
  if [[ "${final_status}" == "0" ]]; then
    echo "T08_STORAGE_E2E_PASS"
  fi
  exit "${final_status}"
}

if [[ "${STORAGE_E2E_SOURCE_ONLY:-0}" == "1" ]]; then
  return 0 2>/dev/null || exit 0
fi

command -v docker >/dev/null
command -v openssl >/dev/null
docker compose version >/dev/null
trap finalize EXIT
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
  /app/tests/storage_e2e/test_bash_gate.py \
  /app/tests/test_storage_e2e_compose_contract.py \
  -q >/dev/null
echo "T08_STORAGE_E2E_CONTRACT_PASS_11"

echo "T08_STORAGE_E2E_STAGE_BROWSER"
docker run --rm --network host \
  --env STORAGE_E2E_CONTROL_TOKEN \
  --mount "type=tmpfs,destination=/app/test-results" \
  --workdir /app \
  "${frontend_image}" \
  sh -lc 'test "$(node -p "require(\"@playwright/test/package.json\").version")" = "1.62.0" &&
    npm exec -- playwright install --with-deps chromium >/dev/null 2>&1 &&
    npm run test:e2e:storage' >/dev/null
echo "T08_STORAGE_E2E_BROWSER_PASS_5"
