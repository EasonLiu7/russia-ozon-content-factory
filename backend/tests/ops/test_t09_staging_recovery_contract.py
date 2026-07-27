from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "staging-ops.sh"
RUNBOOK_PATH = PROJECT_ROOT / "docs" / "runbooks" / "本地与Hostinger隔离预发布.md"


def test_recovery_commands_are_bounded_and_leave_no_temporary_resources() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    for token in (
        "backup",
        "restore-verify",
        "rollback",
        "cleanup-verify",
        "--project",
        "--verify",
        "/var/backups/guangxu-erp/p0-s01-staging",
        "t09-backup-",
        "t09-restore-",
        "pg_dump",
        "pg_restore",
        "pg_isready",
        "SELECT 1",
        "uq_capture_snapshots_account_source_id",
        "minio-data.tar.gz",
        "mc du --json",
        "manifest.json",
        "sha256sum",
        "service_healthy",
        "docker start",
        'trap "cleanup_restore_resources',
        "RESTORE_AUDIT_ENTITY_TYPE",
        "RESTORE_VERIFY_PASS",
        "ROLLBACK_VERIFY_PASS",
        "CLEANUP_VERIFY_PASS",
        "--no-deps",
        "rollback_forward_needed",
        "restore_candidate_after_rollback",
    ):
        assert token in source

    assert "docker system prune" not in source
    assert "docker volume prune" not in source
    assert "alembic downgrade" not in source
    assert "rm -rf" not in source


def test_runbook_documents_retention_restore_and_immutable_rollback() -> None:
    source = RUNBOOK_PATH.read_text(encoding="utf-8")

    for token in (
        "仅保留最近 3 个完整恢复点",
        "独立临时",
        "上一不可变镜像",
        "不执行 Alembic downgrade",
        "cleanup-verify",
    ):
        assert token in source
