#!/usr/bin/env bash
set -euo pipefail

project=""
git_sha=""
beta_url=""
preview_url=""
app_url=""
ops_url=""

usage() {
  printf '%s\n' \
    "Usage: run-p0-s02-public-acceptance.sh --project NAME --git-sha SHA" \
    "  --beta-url HTTPS_URL --preview-url HTTPS_URL" \
    "  --app-url HTTPS_URL --ops-url HTTPS_URL"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project) project="${2:?missing project}"; shift 2 ;;
    --git-sha) git_sha="${2:?missing git sha}"; shift 2 ;;
    --beta-url) beta_url="${2:?missing beta url}"; shift 2 ;;
    --preview-url) preview_url="${2:?missing preview url}"; shift 2 ;;
    --app-url) app_url="${2:?missing app url}"; shift 2 ;;
    --ops-url) ops_url="${2:?missing ops url}"; shift 2 ;;
    *) usage; exit 2 ;;
  esac
done

[[ "${project}" =~ ^[a-z0-9][a-z0-9_-]{2,62}$ ]] || {
  echo "Invalid --project." >&2
  exit 2
}
[[ "${git_sha}" =~ ^[0-9a-f]{12,40}$ && "${git_sha}" != "latest" ]] || {
  echo "--git-sha must be a fixed lowercase commit SHA, never latest." >&2
  exit 2
}
for url in "${beta_url}" "${preview_url}" "${app_url}" "${ops_url}"; do
  [[ "${url}" =~ ^https://[A-Za-z0-9.-]+$ ]] || {
    echo "All public endpoints must be origin-only HTTPS URLs." >&2
    exit 2
  }
done

curl() {
  command curl --retry 15 --retry-connrefused --retry-delay 1 "$@"
}

status_code() {
  curl --silent --show-error --output /dev/null --write-out '%{http_code}' "$1"
}

expect_status() {
  local expected="$1"
  local url="$2"
  local actual
  actual="$(status_code "${url}")"
  [[ "${actual}" == "${expected}" ]] || {
    echo "Unexpected status for ${url}: expected ${expected}, got ${actual}." >&2
    exit 1
  }
}

assert_build_sha() {
  local url="$1"
  local payload
  payload="$(curl --fail --silent --show-error "${url}/api/v1/meta/build")"
  PUBLIC_BUILD_PAYLOAD="${payload}" EXPECTED_GIT_SHA="${git_sha}" python3 - <<'PY'
import json
import os

payload = json.loads(os.environ["PUBLIC_BUILD_PAYLOAD"])
actual = payload.get("git_sha", "")
expected = os.environ["EXPECTED_GIT_SHA"]
if actual != expected:
    raise SystemExit(f"build SHA mismatch: expected={expected} actual={actual}")
if set(payload) != {"git_sha", "version", "channel"}:
    raise SystemExit("build endpoint leaked unexpected fields")
PY
}

curl --fail --silent --show-error "${beta_url}/" >/dev/null
expect_status 404 "${beta_url}/api/v1/health"
expect_status 401 "${preview_url}/"
curl --fail --silent --show-error "${app_url}/" >/dev/null
assert_build_sha "${app_url}"
curl --fail --silent --show-error "${ops_url}/" >/dev/null
assert_build_sha "${ops_url}"

if [[ -n "${PREVIEW_USERNAME:-}" && -n "${PREVIEW_PASSWORD:-}" ]]; then
  curl --fail --silent --show-error \
    --user "${PREVIEW_USERNAME}:${PREVIEW_PASSWORD}" \
    "${preview_url}/" >/dev/null
  payload="$(curl --fail --silent --show-error \
    --user "${PREVIEW_USERNAME}:${PREVIEW_PASSWORD}" \
    "${preview_url}/api/v1/meta/build")"
  PUBLIC_BUILD_PAYLOAD="${payload}" EXPECTED_GIT_SHA="${git_sha}" python3 - <<'PY'
import json
import os

if json.loads(os.environ["PUBLIC_BUILD_PAYLOAD"]).get("git_sha") != os.environ["EXPECTED_GIT_SHA"]:
    raise SystemExit("preview build SHA mismatch")
PY
fi

if [[ -n "${OPS_ACCOUNT_EMAIL:-}" && -n "${OPS_ACCOUNT_PASSWORD:-}" ]]; then
  ops_cookie_jar="$(mktemp)"
  trap 'rm -f -- "${ops_cookie_jar}"' EXIT
  ops_login_payload="$(OPS_ACCOUNT_EMAIL="${OPS_ACCOUNT_EMAIL}" \
    OPS_ACCOUNT_PASSWORD="${OPS_ACCOUNT_PASSWORD}" python3 - <<'PY'
import json
import os

print(json.dumps({
    "email": os.environ["OPS_ACCOUNT_EMAIL"],
    "password": os.environ["OPS_ACCOUNT_PASSWORD"],
}))
PY
  )"
  curl --fail --silent --show-error \
    --cookie-jar "${ops_cookie_jar}" \
    --header "Content-Type: application/json" \
    --header "Origin: ${ops_url}" \
    --data "${ops_login_payload}" \
    "${ops_url}/api/v1/auth/login" >/dev/null
  curl --fail --silent --show-error \
    --cookie "${ops_cookie_jar}" \
    "${ops_url}/api/v1/auth/me" |
    python3 -c \
      'import json,sys; p=json.load(sys.stdin); assert "ops:access" in p["capabilities"]'
  curl --fail --silent --show-error \
    --cookie "${ops_cookie_jar}" \
    "${ops_url}/ops" >/dev/null
  rm -f -- "${ops_cookie_jar}"
  trap - EXIT
fi

if [[ -n "${PUBLIC_OWNER_EMAIL:-}" && -n "${PUBLIC_OWNER_PASSWORD:-}" ]]; then
  cookie_jar="$(mktemp)"
  trap 'rm -f -- "${cookie_jar}"' EXIT
  login_payload="$(PUBLIC_OWNER_EMAIL="${PUBLIC_OWNER_EMAIL}" \
    PUBLIC_OWNER_PASSWORD="${PUBLIC_OWNER_PASSWORD}" python3 - <<'PY'
import json
import os

print(json.dumps({
    "email": os.environ["PUBLIC_OWNER_EMAIL"],
    "password": os.environ["PUBLIC_OWNER_PASSWORD"],
}))
PY
  )"
  curl --fail --silent --show-error \
    --cookie-jar "${cookie_jar}" \
    --header "Content-Type: application/json" \
    --header "Origin: ${app_url}" \
    --data "${login_payload}" \
    "${app_url}/api/v1/auth/login" >/dev/null
  me_payload="$(curl --fail --silent --show-error \
    --cookie "${cookie_jar}" \
    "${app_url}/api/v1/auth/me")"
  read -r organization_id organization_slug workspace_id workspace_slug < <(
    PUBLIC_ME_PAYLOAD="${me_payload}" python3 - <<'PY'
import json
import os

payload = json.loads(os.environ["PUBLIC_ME_PAYLOAD"])
organization = payload["organizations"][0]
workspace = organization["business_spaces"][0]
print(
    organization["id"],
    organization["slug"],
    workspace["id"],
    workspace["slug"],
)
PY
  )
  curl --fail --silent --show-error \
    --cookie "${cookie_jar}" \
    --header "X-Organization-ID: ${organization_id}" \
    --header "X-Business-Space-ID: ${workspace_id}" \
    "${app_url}/api/v1/billing/overview" |
    PUBLIC_EXPECTED_ORGANIZATION_ID="${organization_id}" python3 -c \
      'import json,os,sys; p=json.load(sys.stdin); assert p["organization_id"] == os.environ["PUBLIC_EXPECTED_ORGANIZATION_ID"]; assert p["billing_mode"] == "NON_PRODUCTION"'
  curl --fail --silent --show-error \
    --cookie "${cookie_jar}" \
    "${app_url}/o/${organization_slug}/w/${workspace_slug}/settings/billing" >/dev/null
  rm -f -- "${cookie_jar}"
  trap - EXIT
fi

echo "PUBLIC_ACCEPTANCE_PASS project=${project} git_sha=${git_sha}"
