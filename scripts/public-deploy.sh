#!/usr/bin/env bash
set -euo pipefail

readonly APP_ROOT="/opt/guangxu-erp/public"
readonly ENV_FILE="/etc/guangxu-erp/public.env"
readonly COMPOSE_FILE="compose.public.yaml"
readonly BETA_URL="https://beta.yesri.fun"
readonly PREVIEW_URL="https://preview.yesri.fun"

DRY_RUN=0

usage() {
  printf '%s\n' \
    "用法: public-deploy.sh <preflight|deploy|verify|rollback> [--dry-run]" \
    "环境: GIT_SHA=<40位提交>，回滚时另需 ROLLBACK_SHA=<40位提交>"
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
    printf '缺少命令: %s\n' "$1" >&2
    exit 1
  }
}

load_runtime_environment() {
  [[ -f "${ENV_FILE}" ]] || {
    printf '运行环境文件不存在: %s\n' "${ENV_FILE}" >&2
    exit 1
  }
  run chmod 600 "${ENV_FILE}"
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
  : "${PREVIEW_USERNAME:?请在 ${ENV_FILE} 设置 PREVIEW_USERNAME}"
  : "${PREVIEW_PASSWORD_HASH:?请在 ${ENV_FILE} 设置 PREVIEW_PASSWORD_HASH}"
  : "${APP_VERSION:?请在 ${ENV_FILE} 设置 APP_VERSION}"
}

validate_sha() {
  local candidate="$1"
  [[ "${candidate}" =~ ^[0-9a-f]{40}$ ]] || {
    printf '提交哈希必须是完整 40 位小写十六进制值。\n' >&2
    exit 1
  }
  git rev-parse --verify "${candidate}^{commit}" >/dev/null
}

preflight() {
  require_command git
  require_command docker
  require_command curl
  [[ -d "${APP_ROOT}/.git" ]] || {
    printf '部署目录不是 Git 仓库: %s\n' "${APP_ROOT}" >&2
    exit 1
  }
  cd "${APP_ROOT}"
  load_runtime_environment
  docker compose version >/dev/null
  docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" config >/dev/null
  run docker run --rm \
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
  run docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" build --pull
  run docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" up -d --remove-orphans
}

verify() {
  if [[ "${DRY_RUN}" == "1" ]]; then
    run curl --fail --silent --show-error --location "${BETA_URL}/"
    run curl --fail --silent --show-error "${BETA_URL}/api/v1/health"
    run curl --silent --show-error "${PREVIEW_URL}/"
    return 0
  fi

  run curl --fail --silent --show-error --location "${BETA_URL}/" >/dev/null
  run curl --fail --silent --show-error "${BETA_URL}/api/v1/health" >/dev/null && {
    printf 'beta 域名错误暴露了私有 API。\n' >&2
    exit 1
  }
  printf 'preview 需要 Basic Auth，匿名 401/403 即为预期: %s\n' "${PREVIEW_URL}"
}

command_name="${1:-}"
shift || true
for argument in "$@"; do
  case "${argument}" in
    --dry-run) DRY_RUN=1 ;;
    *) usage; exit 2 ;;
  esac
done

case "${command_name}" in
  preflight)
    preflight
    ;;
  deploy)
    : "${GIT_SHA:?deploy 需要 GIT_SHA}"
    preflight
    deploy_sha "${GIT_SHA}"
    verify
    ;;
  verify)
    verify
    ;;
  rollback)
    : "${ROLLBACK_SHA:?rollback 需要 ROLLBACK_SHA}"
    preflight
    deploy_sha "${ROLLBACK_SHA}"
    verify
    ;;
  *)
    usage
    exit 2
    ;;
esac
