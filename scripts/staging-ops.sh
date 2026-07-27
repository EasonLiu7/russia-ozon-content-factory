#!/usr/bin/env bash
set -euo pipefail

readonly project_name="guangxu-erp-p0-s01-staging"
readonly project_dir="/opt/guangxu-erp/p0-s01-staging"
readonly backup_dir="/var/backups/guangxu-erp/p0-s01-staging"
readonly compose_dir="/docker/guangxu-erp-p0-s01-staging"
readonly staging_subnet="172.31.90.0/24"
readonly app_listener="127.0.0.1:18080"
readonly upload_listener="127.0.0.1:19000"
readonly tunnel_user="guangxu-tunnel"
readonly ssh_dropin="/etc/ssh/sshd_config.d/60-guangxu-tunnel.conf"
readonly swap_file="/swapfile-guangxu-t09"
readonly sysctl_file="/etc/sysctl.d/60-guangxu-t09.conf"
readonly fstab_marker="# guangxu-t09-swap"

dry_run=0
ssh_port=""
console_recovery_confirmed=0
authorized_key_file=""
requested_project=""
verify_rollback=0
previous_sha=""
candidate_sha=""
backup_resume_needed=0
rollback_forward_needed=0

usage() {
  cat <<'EOF'
Usage:
  staging-ops.sh preflight [--dry-run]
  staging-ops.sh host-apply --ssh-port PORT --confirm-console-recovery --authorized-key-file PATH [--dry-run]
  staging-ops.sh host-verify --ssh-port PORT [--dry-run]
  staging-ops.sh host-rollback --ssh-port PORT --confirm-console-recovery [--dry-run]
  staging-ops.sh backup --project guangxu-erp-p0-s01-staging
  staging-ops.sh restore-verify --project guangxu-erp-p0-s01-staging
  staging-ops.sh rollback --project guangxu-erp-p0-s01-staging --previous-sha SHA --candidate-sha SHA --verify
  staging-ops.sh cleanup-verify --project guangxu-erp-p0-s01-staging

The project is fixed to /opt/guangxu-erp/p0-s01-staging and
/var/backups/guangxu-erp/p0-s01-staging. Ports are fixed to
127.0.0.1:18080 and 127.0.0.1:19000. Disk thresholds are 80% stop and 90% halt.
EOF
}

require_project() {
  [[ "${requested_project}" == "${project_name}" ]] || {
    echo "--project must equal ${project_name}." >&2
    return 1
  }
  [[ -f "${compose_dir}/docker-compose.yml" ]] || {
    echo "Hostinger Compose project is unavailable at the approved path." >&2
    return 1
  }
}

compose() {
  docker compose \
    --project-name "${project_name}" \
    --file "${compose_dir}/docker-compose.yml" \
    "$@"
}

run() {
  if [[ "${dry_run}" == "1" ]]; then
    printf 'DRY_RUN'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  "$@"
}

require_command() {
  command -v "$1" >/dev/null || {
    echo "Required command is unavailable: $1" >&2
    return 1
  }
}

require_root() {
  [[ "$(id -u)" == "0" ]] || {
    echo "Host mutation requires root through the approved emergency channel." >&2
    return 1
  }
}

validate_ssh_port() {
  [[ "${ssh_port}" =~ ^[0-9]{1,5}$ ]] &&
    (( ssh_port >= 1 && ssh_port <= 65535 )) || {
      echo "--ssh-port must be the verified active SSH port." >&2
      return 1
    }
}

require_console_recovery() {
  [[ "${console_recovery_confirmed}" == "1" ]] || {
    echo "--confirm-console-recovery is required before firewall or SSH changes." >&2
    return 1
  }
}

disk_guard() {
  local used
  used="$(df -P "${project_dir%/*}" | awk 'NR==2 {gsub(/%/,"",$5); print $5}')"
  [[ "${used}" =~ ^[0-9]+$ ]] || {
    echo "Unable to determine disk usage." >&2
    return 1
  }
  if (( used >= 90 )); then
    echo "Disk usage is ${used}%: halt writes and deployment." >&2
    return 1
  fi
  if (( used >= 80 )); then
    echo "Disk usage is ${used}%: stop new deployment and imports." >&2
    return 1
  fi
  echo "DISK_USAGE_PERCENT=${used}"
}

preflight() {
  require_command docker
  require_command ss
  require_command df
  require_command free
  require_command ip
  docker compose version >/dev/null
  [[ -d "${project_dir%/*}" ]] || {
    echo "Approved parent directory is missing: ${project_dir%/*}" >&2
    return 1
  }
  disk_guard
  free -m
  swapon --show --noheadings || true
  ss -ltnH "sport = :18080 or sport = :19000" || true
  docker network ls --format '{{.Name}} {{.ID}}'
  if ip route show | grep -Fq "${staging_subnet}"; then
    echo "Staging subnet conflicts with an existing host route: ${staging_subnet}" >&2
    return 1
  fi
  echo "PREFLIGHT_PROJECT=${project_name}"
  echo "PREFLIGHT_APP_LISTENER=${app_listener}"
  echo "PREFLIGHT_UPLOAD_LISTENER=${upload_listener}"
}

write_tunnel_dropin() {
  local temporary
  temporary="$(mktemp)"
  cat >"${temporary}" <<EOF
Match User ${tunnel_user}
    AllowTcpForwarding local
    PermitOpen 127.0.0.1:18080 127.0.0.1:19000
    GatewayPorts no
    X11Forwarding no
    AllowAgentForwarding no
    PermitTTY no
    PasswordAuthentication no
    ForceCommand /usr/sbin/nologin
EOF
  run install -o root -g root -m 0644 "${temporary}" "${ssh_dropin}"
  rm -f -- "${temporary}"
}

ensure_swap() {
  if swapon --show=NAME --noheadings | grep -Fxq "${swap_file}"; then
    echo "SWAP_REUSED=${swap_file}"
    return
  fi
  if [[ -n "$(swapon --show=NAME --noheadings)" ]]; then
    echo "SWAP_REUSED=existing"
    return
  fi
  run fallocate -l 2G "${swap_file}"
  run chmod 600 "${swap_file}"
  run mkswap "${swap_file}"
  run swapon "${swap_file}"
  if ! grep -Fq "${fstab_marker}" /etc/fstab; then
    if [[ "${dry_run}" == "1" ]]; then
      echo "DRY_RUN append exact swap entry to /etc/fstab"
    else
      printf '%s none swap sw 0 0 %s\n' "${swap_file}" "${fstab_marker}" >>/etc/fstab
    fi
  fi
  if [[ "${dry_run}" == "1" ]]; then
    echo "DRY_RUN write vm.swappiness=10 to ${sysctl_file}"
  else
    printf 'vm.swappiness=10\n' >"${sysctl_file}"
    sysctl --system >/dev/null
  fi
}

host_apply() {
  require_root
  validate_ssh_port
  require_console_recovery
  [[ -f "${authorized_key_file}" ]] || {
    echo "--authorized-key-file must identify the approved public key file." >&2
    return 1
  }
  require_command ufw
  require_command sshd
  require_command fallocate
  require_command swapon

  run ufw allow "${ssh_port}/tcp" comment "guangxu-t09-ssh"
  run ufw default deny incoming
  run ufw default allow outgoing
  run ufw --force enable

  if ! id "${tunnel_user}" >/dev/null 2>&1; then
    run useradd --create-home --shell /bin/bash "${tunnel_user}"
  fi
  run passwd --lock "${tunnel_user}"
  run install -d -o "${tunnel_user}" -g "${tunnel_user}" -m 0700 "/home/${tunnel_user}/.ssh"
  run install -o "${tunnel_user}" -g "${tunnel_user}" -m 0600 \
    "${authorized_key_file}" "/home/${tunnel_user}/.ssh/authorized_keys"
  write_tunnel_dropin
  run sshd -t
  run systemctl reload ssh
  ensure_swap
  echo "HOST_APPLY_COMPLETE; open a new independent SSH session before closing the current one."
}

host_verify() {
  validate_ssh_port
  require_command ufw
  require_command sshd
  id "${tunnel_user}" >/dev/null
  if id -nG "${tunnel_user}" | tr ' ' '\n' | grep -Eq '^(docker|sudo)$'; then
    echo "Tunnel user has a forbidden privileged group." >&2
    return 1
  fi
  grep -Fq "PermitOpen 127.0.0.1:18080 127.0.0.1:19000" "${ssh_dropin}"
  grep -Fq "AllowTcpForwarding local" "${ssh_dropin}"
  grep -Fq "ForceCommand /usr/sbin/nologin" "${ssh_dropin}"
  grep -Fq "PermitTTY no" "${ssh_dropin}"
  sshd -t
  ufw status | grep -Fq "${ssh_port}/tcp"
  ss -ltnH | awk '{print $4}' | grep -Eq '(^|\[)127\.0\.0\.1:18080$|(^|\[)127\.0\.0\.1:19000$'
  if ss -ltnH | awk '{print $4}' | grep -Eq '(^|\[)(0\.0\.0\.0|\[::\]):(18080|19000)$'; then
    echo "Staging port is exposed beyond loopback." >&2
    return 1
  fi
  echo "HOST_VERIFY_PASS project=${project_name}"
}

host_rollback() {
  require_root
  validate_ssh_port
  require_console_recovery
  run rm -f -- "${ssh_dropin}"
  run sshd -t
  run systemctl reload ssh
  if id "${tunnel_user}" >/dev/null 2>&1; then
    run userdel --remove "${tunnel_user}"
  fi
  if swapon --show=NAME --noheadings | grep -Fxq "${swap_file}"; then
    run swapoff "${swap_file}"
  fi
  if grep -Fq "${fstab_marker}" /etc/fstab; then
    if [[ "${dry_run}" == "1" ]]; then
      echo "DRY_RUN remove exact marked swap entry from /etc/fstab"
    else
      sed -i "\\|${fstab_marker}|d" /etc/fstab
    fi
  fi
  run rm -f -- "${swap_file}" "${sysctl_file}"
  run ufw delete allow "${ssh_port}/tcp"
  echo "HOST_ROLLBACK_COMPLETE"
}

database_count() {
  local table="$1"
  case "${table}" in
    accounts|source_products|skus|capture_snapshots|import_jobs|sku_production_configs|audit_events) ;;
    *)
      echo "Unexpected table requested for backup metadata." >&2
      return 1
      ;;
  esac
  compose exec -T postgres psql \
    --username guangxu \
    --dbname guangxu_staging \
    --tuples-only \
    --no-align \
    --command "SELECT count(*) FROM ${table}"
}

resume_backup_services() {
  if [[ "${backup_resume_needed}" == "1" ]]; then
    docker start \
      "${project_name}-worker-1" \
      "${project_name}-scheduler-1" \
      "${project_name}-caddy-1" >/dev/null
    backup_resume_needed=0
  fi
}

retain_three_complete_backups() {
  local candidate resolved
  local -a complete_backups=()
  mapfile -t complete_backups < <(
    find "${backup_dir}" -mindepth 1 -maxdepth 1 -type d \
      -name 't09-backup-*' -exec test -f '{}/manifest.json' ';' -print |
      sort -r
  )
  if (( ${#complete_backups[@]} <= 3 )); then
    return
  fi
  for candidate in "${complete_backups[@]:3}"; do
    resolved="$(realpath -e "${candidate}")"
    [[ "${resolved}" == "${backup_dir}"/t09-backup-* ]] || {
      echo "Refusing to remove a backup outside the approved directory." >&2
      return 1
    }
    [[ "$(basename "${resolved}")" =~ ^t09-backup-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$ ]] || {
      echo "Refusing to remove a backup with an unexpected name." >&2
      return 1
    }
    find "${resolved}" -depth -delete
  done
}

backup() {
  local run_id destination created_at git_sha alembic_head compose_sha
  local backend_ref frontend_ref backend_id frontend_id postgres_sha postgres_bytes
  local minio_sha minio_bytes minio_summary object_count content_bytes
  local accounts_count products_count skus_count snapshots_count imports_count configs_count audits_count

  require_root
  require_project
  disk_guard
  require_command sha256sum
  require_command python3
  install -d -o root -g root -m 0700 "${backup_dir}"

  run_id="t09-backup-$(date -u +%Y%m%dT%H%M%SZ)-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')"
  destination="${backup_dir}/${run_id}"
  [[ "${destination}" == "${backup_dir}"/t09-backup-* ]]
  install -d -o root -g root -m 0700 "${destination}"

  backend_ref="$(docker inspect --format '{{.Config.Image}}' "${project_name}-backend-1")"
  frontend_ref="$(docker inspect --format '{{.Config.Image}}' "${project_name}-frontend-1")"
  git_sha="${backend_ref##*:}"
  [[ "${git_sha}" =~ ^[0-9a-f]{40}$ ]]
  [[ "${frontend_ref}" == "guangxu-erp-frontend:${git_sha}" ]]
  backend_id="$(docker image inspect --format '{{.Id}}' "${backend_ref}")"
  frontend_id="$(docker image inspect --format '{{.Id}}' "${frontend_ref}")"
  backend_id="${backend_id#sha256:}"
  frontend_id="${frontend_id#sha256:}"
  [[ "${backend_id}" =~ ^[0-9a-f]{64}$ ]]
  [[ "${frontend_id}" =~ ^[0-9a-f]{64}$ ]]
  compose_sha="$(sha256sum "${compose_dir}/docker-compose.yml" | awk '{print $1}')"
  alembic_head="$(compose exec -T postgres psql -U guangxu -d guangxu_staging -Atc \
    'SELECT version_num FROM alembic_version')"

  compose stop caddy scheduler worker >/dev/null
  backup_resume_needed=1
  trap resume_backup_services EXIT

  compose exec -T postgres pg_dump \
    --username guangxu \
    --dbname guangxu_staging \
    --format custom >"${destination}/postgres.dump"

  docker run --rm \
    --volume "${project_name}_minio-data:/data:ro" \
    --volume "${destination}:/backup" \
    alpine:3.22.1 \
    tar -C /data -czf /backup/minio-data.tar.gz .

  accounts_count="$(database_count accounts)"
  products_count="$(database_count source_products)"
  skus_count="$(database_count skus)"
  snapshots_count="$(database_count capture_snapshots)"
  imports_count="$(database_count import_jobs)"
  configs_count="$(database_count sku_production_configs)"
  audits_count="$(database_count audit_events)"
  minio_summary="$(compose exec -T minio sh -euc '
    user="$(cat /run/runtime/minio_user)"
    password="$(cat /run/runtime/minio_password)"
    mc alias set t09-summary http://127.0.0.1:9000 "${user}" "${password}" >/dev/null
    mc du --json t09-summary/guangxu-erp-p0-s01-staging
  ')"
  object_count="$(printf '%s' "${minio_summary}" | python3 -c \
    'import json,sys; print(json.load(sys.stdin)["objects"])')"
  content_bytes="$(printf '%s' "${minio_summary}" | python3 -c \
    'import json,sys; print(json.load(sys.stdin)["size"])')"
  postgres_sha="$(sha256sum "${destination}/postgres.dump" | awk '{print $1}')"
  postgres_bytes="$(stat -c '%s' "${destination}/postgres.dump")"
  minio_sha="$(sha256sum "${destination}/minio-data.tar.gz" | awk '{print $1}')"
  minio_bytes="$(stat -c '%s' "${destination}/minio-data.tar.gz")"
  created_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

  cat >"${destination}/manifest.json.tmp" <<EOF
{
  "schema_version": "1.0",
  "run_id": "${run_id}",
  "created_at": "${created_at}",
  "status": "complete",
  "project": "${project_name}",
  "git_sha": "${git_sha}",
  "alembic_head": "${alembic_head}",
  "compose_sha256": "${compose_sha}",
  "app_images": {
    "backend": {"ref": "${backend_ref}", "image_id": "${backend_id}"},
    "frontend": {"ref": "${frontend_ref}", "image_id": "${frontend_id}"}
  },
  "postgres": {
    "filename": "postgres.dump",
    "format": "custom",
    "byte_size": ${postgres_bytes},
    "sha256": "${postgres_sha}",
    "table_counts": {
      "accounts": ${accounts_count},
      "source_products": ${products_count},
      "skus": ${skus_count},
      "capture_snapshots": ${snapshots_count},
      "import_jobs": ${imports_count},
      "sku_production_configs": ${configs_count},
      "audit_events": ${audits_count}
    }
  },
  "minio": {
    "filename": "minio-data.tar.gz",
    "byte_size": ${minio_bytes},
    "sha256": "${minio_sha}",
    "object_count": ${object_count},
    "content_bytes": ${content_bytes}
  }
}
EOF
  python3 -m json.tool "${destination}/manifest.json.tmp" >/dev/null
  chmod 0600 "${destination}/postgres.dump" "${destination}/minio-data.tar.gz" \
    "${destination}/manifest.json.tmp"
  mv "${destination}/manifest.json.tmp" "${destination}/manifest.json"
  resume_backup_services
  trap - EXIT
  retain_three_complete_backups
  echo "BACKUP_PASS run=${run_id} postgres_sha=${postgres_sha} minio_sha=${minio_sha}"
}

manifest_value() {
  local manifest="$1"
  local path="$2"
  python3 - "${manifest}" "${path}" <<'PY'
import json
import sys

value = json.load(open(sys.argv[1], encoding="utf-8"))
for part in sys.argv[2].split("."):
    value = value[part]
print(value)
PY
}

wait_container_health() {
  local container="$1"
  local service_healthy=""
  local attempt
  for attempt in $(seq 1 60); do
    service_healthy="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "${container}")"
    if [[ "${service_healthy}" == "healthy" || "${service_healthy}" == "running" ]]; then
      return 0
    fi
    sleep 1
  done
  echo "Container did not become healthy: ${container}" >&2
  return 1
}

wait_postgres_ready() {
  local container="$1"
  local attempt
  for attempt in $(seq 1 60); do
    if docker exec "${container}" pg_isready -U guangxu -d guangxu_staging >/dev/null 2>&1 &&
      docker exec "${container}" psql -U guangxu -d guangxu_staging -Atc 'SELECT 1' \
        2>/dev/null | grep -Fxq 1; then
      return 0
    fi
    sleep 1
  done
  echo "Temporary PostgreSQL did not become ready." >&2
  return 1
}

wait_minio_ready() {
  local container="$1"
  local attempt
  for attempt in $(seq 1 60); do
    if docker exec "${container}" mc ready local >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "Temporary MinIO did not become ready." >&2
  return 1
}

wait_redis_ready() {
  local container="$1"
  local attempt
  for attempt in $(seq 1 60); do
    if docker exec "${container}" redis-cli ping 2>/dev/null | grep -Fxq PONG; then
      return 0
    fi
    sleep 1
  done
  echo "Temporary Redis did not become ready." >&2
  return 1
}

wait_backend_ready() {
  local container="$1"
  local attempt
  for attempt in $(seq 1 60); do
    if docker exec "${container}" python -c \
      "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=2)" \
      >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "Temporary backend did not become ready." >&2
  return 1
}

cleanup_restore_resources() {
  local prefix="$1"
  [[ "${prefix}" =~ ^guangxu-t09-restore-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$ ]] || {
    echo "Refusing cleanup for an unexpected restore prefix." >&2
    return 1
  }
  docker rm -f \
    "${prefix}-backend" \
    "${prefix}-redis" \
    "${prefix}-minio" \
    "${prefix}-postgres" >/dev/null 2>&1 || true
  docker volume rm \
    "${prefix}-minio" \
    "${prefix}-postgres" >/dev/null 2>&1 || true
  docker network rm "${prefix}" >/dev/null 2>&1 || true
}

restore_verify() {
  local source manifest run_id prefix network postgres_volume minio_volume
  local postgres_container minio_container redis_container backend_container
  local postgres_sha minio_sha expected actual backend_ref alembic_head
  local minio_summary restored_objects restored_bytes audit_entity_type audit_entity_id

  require_root
  require_project
  require_command python3
  source="$(find "${backup_dir}" -mindepth 1 -maxdepth 1 -type d \
    -name 't09-backup-*' -exec test -f '{}/manifest.json' ';' -print | sort -r | head -n 1)"
  [[ -n "${source}" ]]
  source="$(realpath -e "${source}")"
  [[ "${source}" == "${backup_dir}"/t09-backup-* ]]
  manifest="${source}/manifest.json"
  [[ "$(manifest_value "${manifest}" status)" == "complete" ]]
  [[ "$(manifest_value "${manifest}" project)" == "${project_name}" ]]
  postgres_sha="$(manifest_value "${manifest}" postgres.sha256)"
  minio_sha="$(manifest_value "${manifest}" minio.sha256)"
  [[ "$(sha256sum "${source}/postgres.dump" | awk '{print $1}')" == "${postgres_sha}" ]]
  [[ "$(sha256sum "${source}/minio-data.tar.gz" | awk '{print $1}')" == "${minio_sha}" ]]
  echo "RESTORE_STAGE=manifest-verified"

  run_id="$(date -u +%Y%m%dT%H%M%SZ)-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')"
  prefix="guangxu-t09-restore-${run_id}"
  network="${prefix}"
  postgres_volume="${prefix}-postgres"
  minio_volume="${prefix}-minio"
  postgres_container="${prefix}-postgres"
  minio_container="${prefix}-minio"
  redis_container="${prefix}-redis"
  backend_container="${prefix}-backend"
  trap "cleanup_restore_resources '${prefix}'" EXIT

  docker network create "${network}" >/dev/null
  docker volume create "${postgres_volume}" >/dev/null
  docker volume create "${minio_volume}" >/dev/null
  docker run -d \
    --name "${postgres_container}" \
    --network "${network}" \
    --network-alias postgres \
    --env POSTGRES_DB=guangxu_staging \
    --env POSTGRES_USER=guangxu \
    --env POSTGRES_PASSWORD=restore-only \
    --volume "${postgres_volume}:/var/lib/postgresql/data" \
    postgres:16.9-alpine >/dev/null
  wait_postgres_ready "${postgres_container}"
  docker exec -i "${postgres_container}" pg_restore \
    --username guangxu \
    --dbname guangxu_staging <"${source}/postgres.dump"
  echo "RESTORE_STAGE=postgres-restored"

  docker run --rm \
    --volume "${minio_volume}:/data" \
    --volume "${source}:/backup:ro" \
    alpine:3.22.1 \
    tar -C /data -xzf /backup/minio-data.tar.gz
  docker run -d \
    --name "${minio_container}" \
    --network "${network}" \
    --network-alias minio \
    --env MINIO_ROOT_USER_FILE=/run/runtime/minio_user \
    --env MINIO_ROOT_PASSWORD_FILE=/run/runtime/minio_password \
    --volume "${minio_volume}:/data" \
    --volume "${project_name}_runtime-secrets:/run/runtime:ro" \
    minio/minio:RELEASE.2025-04-22T22-12-26Z \
    server /data --console-address :9001 >/dev/null
  wait_minio_ready "${minio_container}"
  echo "RESTORE_STAGE=minio-restored"
  docker run -d \
    --name "${redis_container}" \
    --network "${network}" \
    --network-alias redis \
    redis:7.4.2-alpine redis-server --appendonly yes >/dev/null
  wait_redis_ready "${redis_container}"

  backend_ref="$(manifest_value "${manifest}" app_images.backend.ref)"
  docker image inspect "${backend_ref}" >/dev/null
  docker run -d \
    --name "${backend_container}" \
    --network "${network}" \
    --network-alias backend \
    --env APP_ENV=staging \
    --env APP_ORIGIN=http://127.0.0.1:18080 \
    --env SESSION_COOKIE_SECURE=false \
    --env DATABASE_URL=postgresql+psycopg://guangxu:restore-only@postgres:5432/guangxu_staging \
    --env REDIS_URL=redis://redis:6379/0 \
    --env S3_ENDPOINT_URL=http://minio:9000 \
    --env S3_PUBLIC_ENDPOINT_URL=http://127.0.0.1:19000 \
    --env S3_BUCKET=guangxu-erp-p0-s01-staging \
    --volume "${project_name}_runtime-secrets:/run/runtime:ro" \
    --entrypoint /bin/sh \
    "${backend_ref}" \
    -euc 'export S3_ACCESS_KEY_ID="$(cat /run/runtime/minio_user)"; export S3_SECRET_ACCESS_KEY="$(cat /run/runtime/minio_password)"; exec uv run uvicorn app.main:app --host 0.0.0.0 --port 8000' >/dev/null
  wait_backend_ready "${backend_container}"
  echo "RESTORE_STAGE=backend-ready"

  alembic_head="$(docker exec "${postgres_container}" psql -U guangxu -d guangxu_staging -Atc \
    'SELECT version_num FROM alembic_version')"
  [[ "${alembic_head}" == "$(manifest_value "${manifest}" alembic_head)" ]]
  for table in accounts source_products skus capture_snapshots import_jobs sku_production_configs audit_events; do
    expected="$(manifest_value "${manifest}" "postgres.table_counts.${table}")"
    actual="$(docker exec "${postgres_container}" psql -U guangxu -d guangxu_staging -Atc \
      "SELECT count(*) FROM ${table}")"
    [[ "${actual}" == "${expected}" ]] || {
      echo "RESTORE_COUNT_MISMATCH table=${table} expected=${expected} actual=${actual}" >&2
      return 1
    }
  done
  actual="$(docker exec "${postgres_container}" psql -U guangxu -d guangxu_staging -Atc \
    "SELECT count(*) FROM pg_constraint WHERE conname IN ('uq_capture_snapshots_account_source_id','uq_production_config_commands_account_key')")"
  (( actual >= 2 )) || {
    echo "RESTORE_CONSTRAINT_MISMATCH expected_at_least=2 actual=${actual}" >&2
    return 1
  }
  minio_summary="$(docker exec "${minio_container}" sh -euc '
    user="$(cat /run/runtime/minio_user)"
    password="$(cat /run/runtime/minio_password)"
    mc alias set t09-summary http://127.0.0.1:9000 "${user}" "${password}" >/dev/null
    mc du --json t09-summary/guangxu-erp-p0-s01-staging
  ')"
  restored_objects="$(printf '%s' "${minio_summary}" | python3 -c \
    'import json,sys; print(json.load(sys.stdin)["objects"])')"
  restored_bytes="$(printf '%s' "${minio_summary}" | python3 -c \
    'import json,sys; print(json.load(sys.stdin)["size"])')"
  expected="$(manifest_value "${manifest}" minio.object_count)"
  [[ "${restored_objects}" == "${expected}" ]] || {
    echo "RESTORE_OBJECT_COUNT_MISMATCH expected=${expected} actual=${restored_objects}" >&2
    return 1
  }
  expected="$(manifest_value "${manifest}" minio.content_bytes)"
  [[ "${restored_bytes}" == "${expected}" ]] || {
    echo "RESTORE_OBJECT_BYTES_MISMATCH expected=${expected} actual=${restored_bytes}" >&2
    return 1
  }
  echo "RESTORE_STAGE=metadata-verified"

  read -r audit_entity_type audit_entity_id < <(
    docker exec "${postgres_container}" psql -U guangxu -d guangxu_staging -At \
      --field-separator=' ' \
      -c "SELECT entity_type, entity_id FROM audit_events WHERE entity_type IN ('import_job','sku_production_config') ORDER BY created_at DESC LIMIT 1"
  )
  [[ "${audit_entity_type}" =~ ^(import_job|sku_production_config)$ ]]
  [[ "${audit_entity_id}" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]]

  docker exec \
    --env RESTORE_AUDIT_ENTITY_TYPE="${audit_entity_type}" \
    --env RESTORE_AUDIT_ENTITY_ID="${audit_entity_id}" \
    -i "${backend_container}" uv run python - <<'PY'
import http.cookiejar
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

base = "http://127.0.0.1:8000"
origin = "http://127.0.0.1:18080"
password = Path("/run/runtime/admin_password").read_text(encoding="utf-8").strip()
cookies = http.cookiejar.CookieJar()
client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
login = urllib.request.Request(
    f"{base}/api/v1/auth/login",
    data=json.dumps({"email": "staging-owner@example.invalid", "password": password}).encode(),
    headers={"Content-Type": "application/json", "Origin": origin},
    method="POST",
)
with client.open(login, timeout=10) as response:
    assert response.status == 204
with client.open(f"{base}/api/v1/auth/me", timeout=10) as response:
    assert json.load(response)["email"] == "staging-owner@example.invalid"
with client.open(f"{base}/api/v1/imports?limit=100", timeout=10) as response:
    imports = json.load(response)["items"]
    assert imports and any(item["status"] == "SUCCEEDED" for item in imports)
audit_query = urllib.parse.urlencode(
    {
        "entity_type": os.environ["RESTORE_AUDIT_ENTITY_TYPE"],
        "entity_id": os.environ["RESTORE_AUDIT_ENTITY_ID"],
        "limit": 100,
    }
)
with client.open(f"{base}/api/v1/audit-events?{audit_query}", timeout=10) as response:
    assert json.load(response)["items"]
print(f"RESTORE_API_READ_PASS imports={len(imports)}")
PY
  echo "RESTORE_STAGE=api-verified"

  cleanup_restore_resources "${prefix}"
  trap - EXIT
  echo "RESTORE_VERIFY_PASS backup=$(basename "${source}")"
}

wait_staging_health() {
  local attempt
  for attempt in $(seq 1 60); do
    if curl --fail --silent http://127.0.0.1:18080/api/v1/health >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "Staging health check did not recover." >&2
  return 1
}

restore_candidate_after_rollback() {
  [[ "${rollback_forward_needed}" == "1" ]] || return 0
  set +e
  echo "Rollback exercise interrupted; restoring candidate ${candidate_sha}." >&2
  GIT_SHA="${candidate_sha}" compose up -d --no-build --pull never --no-deps \
    backend worker scheduler frontend caddy >/dev/null
  wait_staging_health
  rollback_forward_needed=0
  set -e
}

rollback() {
  local before_products after_products current_ref
  require_root
  require_project
  [[ "${verify_rollback}" == "1" ]] || {
    echo "--verify is required for the rollback exercise." >&2
    return 1
  }
  [[ "${previous_sha}" =~ ^[0-9a-f]{40}$ ]]
  [[ "${candidate_sha}" =~ ^[0-9a-f]{40}$ ]]
  for sha in "${previous_sha}" "${candidate_sha}"; do
    docker image inspect "guangxu-erp-backend:${sha}" "guangxu-erp-frontend:${sha}" >/dev/null
  done
  before_products="$(database_count source_products)"

  rollback_forward_needed=1
  trap restore_candidate_after_rollback EXIT
  GIT_SHA="${previous_sha}" compose up -d --no-build --pull never --no-deps \
    backend worker scheduler frontend caddy >/dev/null
  wait_staging_health
  current_ref="$(docker inspect --format '{{.Config.Image}}' "${project_name}-backend-1")"
  [[ "${current_ref}" == "guangxu-erp-backend:${previous_sha}" ]]
  [[ "$(compose exec -T postgres psql -U guangxu -d guangxu_staging -Atc \
    'SELECT version_num FROM alembic_version')" == "0008_sku_production_configs" ]]

  GIT_SHA="${candidate_sha}" compose up -d --no-build --pull never --no-deps \
    backend worker scheduler frontend caddy >/dev/null
  wait_staging_health
  current_ref="$(docker inspect --format '{{.Config.Image}}' "${project_name}-backend-1")"
  [[ "${current_ref}" == "guangxu-erp-backend:${candidate_sha}" ]]
  after_products="$(database_count source_products)"
  [[ "${after_products}" == "${before_products}" ]]
  rollback_forward_needed=0
  trap - EXIT
  echo "ROLLBACK_VERIFY_PASS previous=${previous_sha} candidate=${candidate_sha} products=${after_products}"
}

cleanup_verify() {
  local residual=""
  require_project
  residual="$(
    {
      docker ps -a --format '{{.Names}}'
      docker network ls --format '{{.Name}}'
      docker volume ls --format '{{.Name}}'
    } | grep '^guangxu-t09-restore-' || true
  )"
  [[ -z "${residual}" ]] || {
    echo "Temporary restore resources remain." >&2
    echo "${residual}" >&2
    return 1
  }
  if find "${backup_dir}" -mindepth 1 -maxdepth 1 -type d \
    -name 't09-backup-*' ! -exec test -f '{}/manifest.json' ';' -print -quit |
    grep -q .; then
    echo "An incomplete backup directory remains." >&2
    return 1
  fi
  echo "CLEANUP_VERIFY_PASS project=${project_name}"
}

if [[ "${STAGING_OPS_SOURCE_ONLY:-0}" == "1" ]]; then
  return 0 2>/dev/null || exit 0
fi

[[ $# -gt 0 ]] || {
  usage
  exit 2
}
subcommand="$1"
shift
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ssh-port)
      ssh_port="${2:?--ssh-port requires a value}"
      shift 2
      ;;
    --authorized-key-file)
      authorized_key_file="${2:?--authorized-key-file requires a path}"
      shift 2
      ;;
    --confirm-console-recovery)
      console_recovery_confirmed=1
      shift
      ;;
    --project)
      requested_project="${2:?--project requires a value}"
      shift 2
      ;;
    --verify)
      verify_rollback=1
      shift
      ;;
    --previous-sha)
      previous_sha="${2:?--previous-sha requires a value}"
      shift 2
      ;;
    --candidate-sha)
      candidate_sha="${2:?--candidate-sha requires a value}"
      shift 2
      ;;
    --dry-run)
      dry_run=1
      shift
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage
      exit 2
      ;;
  esac
done

case "${subcommand}" in
  preflight) preflight ;;
  host-apply) host_apply ;;
  host-verify) host_verify ;;
  host-rollback) host_rollback ;;
  backup) backup ;;
  restore-verify) restore_verify ;;
  rollback) rollback ;;
  cleanup-verify) cleanup_verify ;;
  *)
    usage
    exit 2
    ;;
esac
