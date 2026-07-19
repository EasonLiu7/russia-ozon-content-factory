"""建立上传批次与上传项目表。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "0002_upload_batches_items"
down_revision: str | None = "0001_accounts_sessions_audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "upload_batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_platform", sa.String(length=4), nullable=False),
        sa.Column("supplier_product_id", sa.String(length=128), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("request_digest", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=18), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("total_byte_size", sa.BigInteger(), nullable=False),
        sa.Column("cleanup_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("source_platform = '1688'", name="ck_upload_batches_source_platform"),
        sa.CheckConstraint("item_count BETWEEN 1 AND 200", name="ck_upload_batches_item_count"),
        sa.CheckConstraint(
            "total_byte_size BETWEEN 1 AND 2147483648", name="ck_upload_batches_total_byte_size"
        ),
        sa.CheckConstraint(
            "status IN ('open', 'partially_uploaded', 'ready_to_confirm', "
            "'confirmed', 'blocked', 'expired')",
            name="ck_upload_batches_status",
        ),
        sa.CheckConstraint("cleanup_after > created_at", name="ck_upload_batches_cleanup_after"),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name="fk_upload_batches_account_id_accounts",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_upload_batches"),
        sa.UniqueConstraint("snapshot_id", name="uq_upload_batches_snapshot_id"),
        sa.UniqueConstraint(
            "account_id", "idempotency_key", name="uq_upload_batches_account_idempotency"
        ),
    )
    op.create_index(
        "ix_upload_batches_account_status_cleanup_after",
        "upload_batches",
        ["account_id", "status", "cleanup_after"],
        unique=False,
    )

    op.create_table(
        "upload_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.String(length=128), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=32), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("checksum_sha256_base64", sa.String(length=44), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("presign_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_code", sa.String(length=120), nullable=True),
        sa.Column("cleanup_attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "content_type IN ('image/jpeg', 'image/png', 'image/webp')",
            name="ck_upload_items_content_type",
        ),
        sa.CheckConstraint("byte_size BETWEEN 1 AND 52428800", name="ck_upload_items_byte_size"),
        sa.CheckConstraint("sha256_hex ~ '^[0-9a-f]{64}$'", name="ck_upload_items_sha256_hex"),
        sa.CheckConstraint(
            "status IN ('pending', 'uploaded', 'confirmed', 'failed_integrity', "
            "'expired', 'cleanup_pending', 'cleaned')",
            name="ck_upload_items_status",
        ),
        sa.CheckConstraint("cleanup_attempts >= 0", name="ck_upload_items_cleanup_attempts"),
        sa.CheckConstraint(
            "length(original_filename) BETWEEN 1 AND 255", name="ck_upload_items_original_filename"
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["upload_batches.id"],
            name="fk_upload_items_batch_id_upload_batches",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_upload_items"),
        sa.UniqueConstraint("object_key", name="uq_upload_items_object_key"),
        sa.UniqueConstraint("batch_id", "client_id", name="uq_upload_items_batch_client"),
    )
    op.create_index(
        "ix_upload_items_batch_status", "upload_items", ["batch_id", "status"], unique=False
    )


def downgrade() -> None:
    op.drop_table("upload_items")
    op.drop_table("upload_batches")
