#!/usr/bin/env bash
set -euo pipefail

git_sha=""
readonly project_dir="/opt/guangxu-erp/p0-s01-staging"
readonly project_name="guangxu-erp-p0-s01-staging"

usage() {
  echo "Usage: $0 --git-sha SHA" >&2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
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

[[ "${git_sha}" =~ ^[0-9a-f]{12,40}$ ]] || {
  echo "Git SHA must contain 12 to 40 lowercase hexadecimal characters." >&2
  exit 2
}
[[ -d "${project_dir}/.git" ]] || {
  echo "The exact staging checkout is unavailable." >&2
  exit 1
}

actual_sha="$(git -C "${project_dir}" rev-parse HEAD)"
[[ "${actual_sha}" == "${git_sha}" ]] || {
  echo "The staging checkout does not match the requested Git SHA." >&2
  exit 1
}

if [[ "${STAGING_IMAGE_BUILD_SOURCE_ONLY:-0}" == "1" ]]; then
  return 0 2>/dev/null || exit 0
fi

export GIT_SHA="${git_sha}"
docker compose \
  --project-name "${project_name}" \
  --file "${project_dir}/compose.staging.yaml" \
  build backend frontend

backend_image="guangxu-erp-backend:${git_sha}"
frontend_image="guangxu-erp-frontend:${git_sha}"
docker image inspect "${backend_image}" "${frontend_image}" >/dev/null

echo "STAGING_IMAGE_BUILD_PASS sha=${git_sha}"
