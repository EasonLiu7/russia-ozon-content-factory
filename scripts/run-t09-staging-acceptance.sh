#!/usr/bin/env bash
set -euo pipefail

project=""
app_url=""
upload_url=""
git_sha=""
readonly project_dir="/opt/guangxu-erp/p0-s01-staging"
readonly expected_project="guangxu-erp-p0-s01-staging"
readonly expected_app_url="http://127.0.0.1:18080"
readonly expected_upload_url="http://127.0.0.1:19000"

usage() {
  echo "Usage: $0 --project NAME --app-url URL --upload-url URL --git-sha SHA" >&2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project)
      project="${2:?--project requires a value}"
      shift 2
      ;;
    --app-url)
      app_url="${2:?--app-url requires a value}"
      shift 2
      ;;
    --upload-url)
      upload_url="${2:?--upload-url requires a value}"
      shift 2
      ;;
    --git-sha)
      git_sha="${2:?--git-sha requires a value}"
      shift 2
      ;;
    *)
      usage
      exit 2
      ;;
  esac
done

[[ "${project}" == "${expected_project}" ]] || {
  echo "Unexpected staging project." >&2
  exit 2
}
[[ "${app_url}" == "${expected_app_url}" ]] || {
  echo "Unexpected app URL." >&2
  exit 2
}
[[ "${upload_url}" == "${expected_upload_url}" ]] || {
  echo "Unexpected upload URL." >&2
  exit 2
}
[[ "${git_sha}" =~ ^[0-9a-f]{12,40}$ ]] || {
  echo "Git SHA must contain 12 to 40 lowercase hexadecimal characters." >&2
  exit 2
}
[[ "${git_sha}" != ":latest" ]] || {
  echo "The latest tag is forbidden." >&2
  exit 2
}

if [[ "${STAGING_ACCEPTANCE_SOURCE_ONLY:-0}" == "1" ]]; then
  return 0 2>/dev/null || exit 0
fi

export GIT_SHA="${git_sha}"
compose=(
  docker compose
  --project-name "${project}"
  --file "${project_dir}/compose.staging.yaml"
)
run_id="t09-$(date -u +%Y%m%dT%H%M%SZ)-$RANDOM"
echo "STAGING_ACCEPTANCE_RUN=${run_id}"
export STAGING_ACCEPTANCE_RUN_ID="${run_id}"

"${compose[@]}" config --quiet
"${compose[@]}" ps --status running
curl --fail --silent --show-error "${app_url}/api/v1/health" >/dev/null

export STAGING_ADMIN_EMAIL="staging-owner@example.invalid"
STAGING_ADMIN_PASSWORD="$("${compose[@]}" exec -T backend cat /run/runtime/admin_password)"
export STAGING_ADMIN_PASSWORD
[[ -n "${STAGING_ADMIN_PASSWORD}" ]] || {
  echo "Runtime staging credential is unavailable." >&2
  exit 1
}

frontend_image="guangxu-erp-frontend:${git_sha}"
[[ "${frontend_image}" != *":latest" ]]
docker run --rm --network host \
  --env STAGING_ADMIN_EMAIL \
  --env STAGING_ADMIN_PASSWORD \
  --env STAGING_ACCEPTANCE_RUN_ID \
  --volume "${project_dir}/backend/tests/fixtures/imports:/backend/tests/fixtures/imports:ro" \
  --volume "${project_dir}/frontend/e2e:/app/e2e:ro" \
  --workdir /app \
  "${frontend_image}" \
  sh -euc '
    npm exec -- playwright install --with-deps chromium >/dev/null 2>&1
    npm run e2e:staging
  '
unset STAGING_ACCEPTANCE_RUN_ID STAGING_ADMIN_PASSWORD

echo "STAGING_ACCEPTANCE_PASS run=${run_id}"
