from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "staging-ops.sh"
RUNBOOK_PATH = PROJECT_ROOT / "docs" / "runbooks" / "本地与Hostinger隔离预发布.md"


def test_host_script_has_explicit_safe_subcommands_and_guards() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    for subcommand in ("preflight", "host-apply", "host-verify", "host-rollback"):
        assert subcommand in source
    for boundary in (
        "/opt/guangxu-erp/p0-s01-staging",
        "/var/backups/guangxu-erp/p0-s01-staging",
        "guangxu-erp-p0-s01-staging",
        "127.0.0.1:18080",
        "127.0.0.1:19000",
        "172.31.90.0/24",
        "--ssh-port",
        "--confirm-console-recovery",
        "--dry-run",
        "80",
        "90",
    ):
        assert boundary in source

    assert "set -euo pipefail" in source
    assert "rm -rf" not in source
    assert "usermod -aG docker" not in source
    assert "PermitOpen 127.0.0.1:18080 127.0.0.1:19000" in source
    assert "AllowTcpForwarding local" in source
    assert "ForceCommand /usr/sbin/nologin" in source
    assert "PermitTTY no" in source
    assert "2G" in source
    assert "vm.swappiness=10" in source


def test_host_verify_uses_valid_extended_regular_expressions() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    assert r"grep -Eq '(^|\[)127\.0\.0\.1:18080$|(^|\[)127\.0\.0\.1:19000$'" in source
    assert r"grep -Eq '(^|\[)(0\.0\.0\.0|\[::\]):(18080|19000)$'" in source
    assert r"grep -Eq '(^|\\[)" not in source


def test_runbook_keeps_hostinger_primary_and_secrets_out_of_git() -> None:
    source = RUNBOOK_PATH.read_text(encoding="utf-8")

    assert "Hostinger Docker 管理器/API" in source
    assert "root SSH" in source
    assert "应急" in source
    assert "127.0.0.1:18080" in source
    assert "127.0.0.1:19000" in source
    assert "不写入仓库" in source
    assert "Hostinger 控制台" in source
