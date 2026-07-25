"""建立导入任务、状态历史与发件箱持久化模型。"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "0006_import_jobs"
down_revision: str | None = "0005_catalog_correction_order"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_IMPORT_STATUSES = (
    "'UPLOADING', 'READY_TO_CONFIRM', 'QUEUED', 'VALIDATING', 'SPLITTING_SKUS', "
    "'SUCCEEDED', 'FAILED_RETRYABLE', 'FAILED_BLOCKED'"
)


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_upload_batches_account_id", "upload_batches", ["account_id", "id"]
    )
    op.create_unique_constraint(
        "uq_capture_attempts_account_id", "capture_attempts", ["account_id", "id"]
    )
    op.create_table(
        "import_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("upload_batch_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("request_digest", sa.String(length=64), nullable=False),
        sa.Column("manifest_schema_version", sa.String(length=8), nullable=False),
        sa.Column("manifest_semantic_digest", sa.String(length=64), nullable=False),
        sa.Column("manifest_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=True),
        sa.Column("snapshot_reused", sa.Boolean(), nullable=True),
        sa.Column("catalog_attempt_id", sa.Uuid(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processing_lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=120), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("manifest_schema_version = '1.1'", name="ck_import_jobs_schema_version"),
        sa.CheckConstraint(f"status IN ({_IMPORT_STATUSES})", name="ck_import_jobs_status"),
        sa.CheckConstraint("attempt_count BETWEEN 0 AND 3", name="ck_import_jobs_attempt_count"),
        sa.CheckConstraint("row_version >= 1", name="ck_import_jobs_row_version"),
        sa.CheckConstraint(
            "(snapshot_id IS NULL AND snapshot_reused IS NULL) OR "
            "(snapshot_id IS NOT NULL AND snapshot_reused IS NOT NULL)",
            name="ck_import_jobs_snapshot_reused",
        ),
        sa.CheckConstraint(
            "(status = 'SUCCEEDED' AND snapshot_id IS NOT NULL AND completed_at IS NOT NULL "
            "AND last_error_code IS NULL AND next_retry_at IS NULL) OR "
            "(status = 'FAILED_BLOCKED' AND completed_at IS NOT NULL "
            "AND last_error_code IS NOT NULL AND next_retry_at IS NULL) OR "
            "(status = 'FAILED_RETRYABLE' AND completed_at IS NULL "
            "AND last_error_code IS NOT NULL AND next_retry_at IS NOT NULL) OR "
            "(status NOT IN ('SUCCEEDED', 'FAILED_BLOCKED', 'FAILED_RETRYABLE') "
            "AND completed_at IS NULL AND next_retry_at IS NULL)",
            name="ck_import_jobs_status_result",
        ),
        sa.CheckConstraint(
            "(processing_lease_until IS NULL AND heartbeat_at IS NULL) OR "
            "(processing_lease_until IS NOT NULL AND heartbeat_at IS NOT NULL "
            "AND heartbeat_at <= processing_lease_until)",
            name="ck_import_jobs_processing_lease",
        ),
        sa.CheckConstraint(
            "request_digest ~ '^[0-9a-f]{64}$'", name="ck_import_jobs_request_digest"
        ),
        sa.CheckConstraint(
            "manifest_semantic_digest ~ '^[0-9a-f]{64}$'",
            name="ck_import_jobs_manifest_semantic_digest",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name="fk_import_jobs_account", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "upload_batch_id"],
            ["upload_batches.account_id", "upload_batches.id"],
            name="fk_import_jobs_account_upload_batch",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "snapshot_id"],
            ["capture_snapshots.account_id", "capture_snapshots.id"],
            name="fk_import_jobs_account_snapshot",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "catalog_attempt_id"],
            ["capture_attempts.account_id", "capture_attempts.id"],
            name="fk_import_jobs_account_catalog_attempt",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_import_jobs"),
        sa.UniqueConstraint("account_id", "id", name="uq_import_jobs_account_id"),
        sa.UniqueConstraint(
            "account_id", "idempotency_key", name="uq_import_jobs_account_idempotency"
        ),
        sa.UniqueConstraint(
            "account_id", "upload_batch_id", name="uq_import_jobs_account_upload_batch"
        ),
    )
    op.create_index(
        "ix_import_jobs_account_status_created_at",
        "import_jobs",
        ["account_id", "status", "created_at"],
        unique=False,
    )
    op.create_index("ix_import_jobs_retry", "import_jobs", ["status", "next_retry_at"], unique=False)

    op.create_table(
        "import_job_transitions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("import_job_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=20), nullable=True),
        sa.Column("to_status", sa.String(length=20), nullable=False),
        sa.Column("reason_code", sa.String(length=120), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN ({_IMPORT_STATUSES})",
            name="ck_import_job_transitions_from_status",
        ),
        sa.CheckConstraint(
            f"to_status IN ({_IMPORT_STATUSES})", name="ck_import_job_transitions_to_status"
        ),
        sa.CheckConstraint(
            "length(trim(reason_code)) > 0", name="ck_import_job_transitions_reason_code"
        ),
        sa.CheckConstraint(
            "attempt_number BETWEEN 0 AND 3", name="ck_import_job_transitions_attempt_number"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "import_job_id"],
            ["import_jobs.account_id", "import_jobs.id"],
            name="fk_import_job_transitions_account_job",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_import_job_transitions"),
    )
    op.create_index(
        "ix_import_job_transitions_job_created_at",
        "import_job_transitions",
        ["import_job_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "import_dispatch_outbox",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("import_job_id", sa.Uuid(), nullable=False),
        sa.Column("dispatch_generation", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.String(length=256), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="PENDING", nullable=False),
        sa.Column("claim_token", sa.Uuid(), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('PENDING', 'CLAIMED', 'SENT')", name="ck_import_dispatch_outbox_status"
        ),
        sa.CheckConstraint("dispatch_generation >= 1", name="ck_import_dispatch_outbox_generation"),
        sa.CheckConstraint("attempt_count BETWEEN 0 AND 3", name="ck_import_dispatch_outbox_attempt_count"),
        sa.CheckConstraint(
            "(status = 'PENDING' AND claim_token IS NULL AND lease_until IS NULL "
            "AND sent_at IS NULL) OR "
            "(status = 'CLAIMED' AND claim_token IS NOT NULL AND lease_until IS NOT NULL "
            "AND sent_at IS NULL) OR "
            "(status = 'SENT' AND claim_token IS NULL AND lease_until IS NULL "
            "AND sent_at IS NOT NULL)",
            name="ck_import_dispatch_outbox_status_fields",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "import_job_id"],
            ["import_jobs.account_id", "import_jobs.id"],
            name="fk_import_dispatch_outbox_account_job",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_import_dispatch_outbox"),
        sa.UniqueConstraint(
            "import_job_id", "dispatch_generation", name="uq_import_dispatch_outbox_job_generation"
        ),
        sa.UniqueConstraint("task_id", name="uq_import_dispatch_outbox_task_id"),
    )
    op.create_index(
        "ix_import_dispatch_outbox_status_created_at",
        "import_dispatch_outbox",
        ["status", "created_at"],
        unique=False,
    )

    op.execute(
        """
        CREATE FUNCTION import_guard_job_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF NEW.manifest_json IS DISTINCT FROM OLD.manifest_json
               OR NEW.request_digest IS DISTINCT FROM OLD.request_digest
               OR NEW.upload_batch_id IS DISTINCT FROM OLD.upload_batch_id THEN
                RAISE EXCEPTION USING MESSAGE = 'IMPORT_JOB_IMMUTABLE';
            END IF;
            IF OLD.status IN ('SUCCEEDED', 'FAILED_BLOCKED')
               AND NEW.status IS DISTINCT FROM OLD.status THEN
                RAISE EXCEPTION USING MESSAGE = 'IMPORT_JOB_TERMINAL';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION import_guard_transition_append_only()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION USING MESSAGE = 'IMPORT_TRANSITION_APPEND_ONLY';
        END;
        $$
        """
    )
    op.execute(
        """CREATE TRIGGER trg_import_jobs_mutation_guard
        BEFORE UPDATE ON import_jobs
        FOR EACH ROW EXECUTE FUNCTION import_guard_job_mutation()"""
    )
    op.execute(
        """CREATE TRIGGER trg_import_job_transitions_append_only
        BEFORE UPDATE OR DELETE ON import_job_transitions
        FOR EACH ROW EXECUTE FUNCTION import_guard_transition_append_only()"""
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER trg_import_job_transitions_append_only ON import_job_transitions")
    op.execute("DROP TRIGGER trg_import_jobs_mutation_guard ON import_jobs")
    op.execute("DROP FUNCTION import_guard_transition_append_only()")
    op.execute("DROP FUNCTION import_guard_job_mutation()")
    op.drop_index("ix_import_dispatch_outbox_status_created_at", table_name="import_dispatch_outbox")
    op.drop_table("import_dispatch_outbox")
    op.drop_index("ix_import_job_transitions_job_created_at", table_name="import_job_transitions")
    op.drop_table("import_job_transitions")
    op.drop_index("ix_import_jobs_retry", table_name="import_jobs")
    op.drop_index("ix_import_jobs_account_status_created_at", table_name="import_jobs")
    op.drop_table("import_jobs")
    op.drop_constraint("uq_capture_attempts_account_id", "capture_attempts", type_="unique")
    op.drop_constraint("uq_upload_batches_account_id", "upload_batches", type_="unique")
