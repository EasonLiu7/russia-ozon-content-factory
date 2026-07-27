#!/usr/bin/env bash
set -euo pipefail

readonly project_name="guangxu-erp-p0-s01-staging"
readonly project_dir="/opt/guangxu-erp/p0-s01-staging"
readonly backup_dir="/var/backups/guangxu-erp/p0-s01-staging"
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

usage() {
  cat <<'EOF'
Usage:
  staging-ops.sh preflight [--dry-run]
  staging-ops.sh host-apply --ssh-port PORT --confirm-console-recovery --authorized-key-file PATH [--dry-run]
  staging-ops.sh host-verify --ssh-port PORT [--dry-run]
  staging-ops.sh host-rollback --ssh-port PORT --confirm-console-recovery [--dry-run]

The project is fixed to /opt/guangxu-erp/p0-s01-staging and
/var/backups/guangxu-erp/p0-s01-staging. Ports are fixed to
127.0.0.1:18080 and 127.0.0.1:19000. Disk thresholds are 80% stop and 90% halt.
EOF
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
  ss -ltnH | awk '{print $4}' | grep -Eq '(^|\\[)127\\.0\\.0\\.1:18080$|(^|\\[)127\\.0\\.0\\.1:19000$'
  if ss -ltnH | awk '{print $4}' | grep -Eq '(^|\\[)(0\\.0\\.0\\.0|\\[::\\]):(18080|19000)$'; then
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
  *)
    usage
    exit 2
    ;;
esac
