#!/usr/bin/env bash
set -euo pipefail

readonly APP_ROOT="/opt/guangxu-erp/public"
readonly ENV_FILE="/etc/guangxu-erp/public.env"
readonly OPS_PASSWORD_FILE="/etc/guangxu-erp/ops-account-password"
readonly AI_IMAGE_KEY_FILE="/etc/guangxu-erp/ai-image-api-key"
readonly OZON_CLIENT_ID_FILE="/etc/guangxu-erp/ozon-client-id"
readonly OZON_API_KEY_FILE="/etc/guangxu-erp/ozon-api-key"
readonly COMPOSE_FILE="compose.public.yaml"
readonly PROJECT_NAME="guangxu-erp-p0-s02"

DRY_RUN=0

usage() {
  printf '%s\n' \
    "Usage: public-deploy.sh <preflight|deploy|verify|rollback> [--dry-run]" \
    "Environment: GIT_SHA=fixed-40-character-commit; rollback also needs ROLLBACK_SHA."
}

run() {
  if [[ "${DRY_RUN}" == "1" ]]; then
    printf 'DRY-RUN:'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  "$@"
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || {
    printf 'Required command is missing: %s\n' "$1" >&2
    exit 1
  }
}

load_runtime_environment() {
  [[ -f "${ENV_FILE}" ]] || {
    printf 'Runtime environment file does not exist: %s\n' "${ENV_FILE}" >&2
    exit 1
  }
  run chmod 600 "${ENV_FILE}"
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
  : "${APP_VERSION:?set APP_VERSION in ${ENV_FILE}}"
  : "${PREVIEW_USERNAME:?set PREVIEW_USERNAME in ${ENV_FILE}}"
  : "${PREVIEW_PASSWORD_HASH:?set PREVIEW_PASSWORD_HASH in ${ENV_FILE}}"
  : "${OPS_ACCOUNT_EMAIL:=ops@yesri.fun}"
  export OPS_ACCOUNT_EMAIL
  [[ -s "${OPS_PASSWORD_FILE}" ]] || {
    printf 'OPS account password file is missing or empty: %s\n' "${OPS_PASSWORD_FILE}" >&2
    exit 1
  }
  run chmod 600 "${OPS_PASSWORD_FILE}"
  if [[ "${AI_IMAGE_ENABLED:-false}" == "true" ]]; then
    [[ -s "${AI_IMAGE_KEY_FILE}" ]] || {
      printf 'AI image API key file is missing or empty: %s\n' "${AI_IMAGE_KEY_FILE}" >&2
      exit 1
    }
    run chmod 600 "${AI_IMAGE_KEY_FILE}"
  fi
  if [[ "${OZON_READ_ENABLED:-false}" == "true" ]]; then
    [[ -s "${OZON_CLIENT_ID_FILE}" ]] || {
      printf 'Ozon Client ID file is missing or empty: %s\n' "${OZON_CLIENT_ID_FILE}" >&2
      exit 1
    }
    [[ -s "${OZON_API_KEY_FILE}" ]] || {
      printf 'Ozon API key file is missing or empty: %s\n' "${OZON_API_KEY_FILE}" >&2
      exit 1
    }
    run chmod 600 "${OZON_CLIENT_ID_FILE}" "${OZON_API_KEY_FILE}"
  fi
}

validate_sha() {
  local candidate="$1"
  [[ "${candidate}" =~ ^[0-9a-f]{40}$ ]] || {
    printf 'Deployment requires a fixed 40-character lowercase Git SHA.\n' >&2
    exit 1
  }
  [[ "${candidate}" != "latest" ]]
  git rev-parse --verify "${candidate}^{commit}" >/dev/null
}

persist_git_sha() {
  local target_sha="$1"
  local temporary_file="${ENV_FILE}.tmp.$$"
  validate_sha "${target_sha}"
  if [[ "${DRY_RUN}" == "1" ]]; then
    printf 'DRY-RUN: persist verified GIT_SHA=%s in %s\n' "${target_sha}" "${ENV_FILE}"
    return 0
  fi
  umask 077
  if ! awk -v sha="${target_sha}" '
    BEGIN { updated = 0 }
    /^[[:space:]]*(export[[:space:]]+)?GIT_SHA=/ {
      print "GIT_SHA=" sha
      updated = 1
      next
    }
    { print }
    END {
      if (updated == 0) {
        print "GIT_SHA=" sha
      }
    }
  ' "${ENV_FILE}" >"${temporary_file}"; then
    rm -f -- "${temporary_file}"
    return 1
  fi
  chmod 600 "${temporary_file}"
  mv -f -- "${temporary_file}" "${ENV_FILE}"
}

compose() {
  docker compose \
    --project-name "${PROJECT_NAME}" \
    --env-file "${ENV_FILE}" \
    --file "${COMPOSE_FILE}" \
    "$@"
}

preflight() {
  require_command git
  require_command docker
  require_command curl
  [[ -d "${APP_ROOT}/.git" ]] || {
    printf 'Deployment directory is not a Git repository: %s\n' "${APP_ROOT}" >&2
    exit 1
  }
  cd "${APP_ROOT}"
  load_runtime_environment
  docker compose version >/dev/null
  compose config >/dev/null
  run docker run --rm \
    -e "ACME_EMAIL=${ACME_EMAIL:-ops@yesri.fun}" \
    -e "BETA_DOMAIN=${BETA_DOMAIN:-beta.yesri.fun}" \
    -e "PREVIEW_DOMAIN=${PREVIEW_DOMAIN:-preview.yesri.fun}" \
    -e "APP_DOMAIN=${APP_DOMAIN:-app.yesri.fun}" \
    -e "OPS_DOMAIN=${OPS_DOMAIN:-ops.yesri.fun}" \
    -e "PREVIEW_USERNAME=${PREVIEW_USERNAME}" \
    -e "PREVIEW_PASSWORD_HASH=${PREVIEW_PASSWORD_HASH}" \
    -v "${APP_ROOT}/infra/caddy/Caddyfile.public:/etc/caddy/Caddyfile:ro" \
    caddy:2.10.0-alpine caddy validate --config /etc/caddy/Caddyfile
}

deploy_sha() {
  local target_sha="$1"
  cd "${APP_ROOT}"
  load_runtime_environment
  validate_sha "${target_sha}"
  export GIT_SHA="${target_sha}"
  run git switch --detach "${target_sha}"
  run compose build --pull
  run compose up -d --remove-orphans
}

verify() {
  local candidate="${GIT_SHA:?verify requires GIT_SHA}"
  cd "${APP_ROOT}"
  load_runtime_environment
  validate_sha "${candidate}"
  PREVIEW_USERNAME="${PREVIEW_USERNAME}" \
  PREVIEW_PASSWORD="${PREVIEW_PASSWORD:-}" \
  OPS_ACCOUNT_EMAIL="${OPS_ACCOUNT_EMAIL}" \
  OPS_ACCOUNT_PASSWORD="$(cat "${OPS_PASSWORD_FILE}")" \
    bash scripts/run-p0-s02-public-acceptance.sh \
      --project "${PROJECT_NAME}" \
      --git-sha "${candidate}" \
      --beta-url "https://${BETA_DOMAIN:-beta.yesri.fun}" \
      --preview-url "https://${PREVIEW_DOMAIN:-preview.yesri.fun}" \
      --app-url "https://${APP_DOMAIN:-app.yesri.fun}" \
      --ops-url "https://${OPS_DOMAIN:-ops.yesri.fun}"
}

command_name="${1:-}"
shift || true
for argument in "$@"; do
  case "${argument}" in
    --dry-run) DRY_RUN=1 ;;
    *) usage; exit 2 ;;
  esac
done

readonly requested_git_sha="${GIT_SHA:-}"
readonly requested_rollback_sha="${ROLLBACK_SHA:-}"

case "${command_name}" in
  preflight)
    preflight
    ;;
  deploy)
    : "${requested_git_sha:?deploy requires GIT_SHA}"
    preflight
    deploy_sha "${requested_git_sha}"
    export GIT_SHA="${requested_git_sha}"
    verify
    persist_git_sha "${requested_git_sha}"
    ;;
  verify)
    : "${requested_git_sha:?verify requires GIT_SHA}"
    preflight
    export GIT_SHA="${requested_git_sha}"
    verify
    ;;
  rollback)
    : "${requested_rollback_sha:?rollback requires ROLLBACK_SHA}"
    preflight
    deploy_sha "${requested_rollback_sha}"
    export GIT_SHA="${requested_rollback_sha}"
    verify
    persist_git_sha "${requested_rollback_sha}"
    ;;
  *)
    usage
    exit 2
    ;;
esac
