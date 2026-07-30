from __future__ import annotations

from datetime import UTC, datetime, timedelta
from io import StringIO
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import BigInteger, Connection, inspect, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.modules.accounts.models import Account
# Register every catalog table referenced by ImportJob foreign keys in shared metadata.
from app.modules.catalog import models as catalog_models  # noqa: F401
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob
from app.modules.imports.repository import ImportRepository
from app.modules.storage.models import UploadBatch, UploadBatchStatus


REVISION = "0007_import_outbox_retry"


def test_import_outbox_retry_migration_is_the_registered_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))

    assert script.get_current_head() == "0019_operations_sync_foundation"
    revision = script.get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == "0006_import_jobs"


def test_import_outbox_retry_offline_ddl_replaces_the_attempt_constraint() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)

    command.upgrade(config, "head", sql=True)

    ddl = output.getvalue()
    assert "ALTER COLUMN attempt_count TYPE BIGINT" in ddl
    assert "DROP CONSTRAINT ck_import_dispatch_outbox_attempt_count" in ddl
    assert "CHECK (attempt_count >= 0)" in ddl
    assert ddl.index("ALTER COLUMN attempt_count TYPE BIGINT") < ddl.index(
        "DROP CONSTRAINT ck_import_dispatch_outbox_attempt_count"
    )

    downgrade_output = StringIO()
    downgrade_config = Config("alembic.ini", output_buffer=downgrade_output)
    command.downgrade(downgrade_config, f"{REVISION}:0006_import_jobs", sql=True)
    downgrade_ddl = downgrade_output.getvalue()
    assert "IMPORT_OUTBOX_DOWNGRADE_ATTEMPTS_EXCEED_THREE" in downgrade_ddl
    assert "ALTER COLUMN attempt_count TYPE INTEGER" in downgrade_ddl
    assert "USING attempt_count::integer" in downgrade_ddl
    assert "CHECK (attempt_count >= 0 AND attempt_count <= 3)" in downgrade_ddl
    assert downgrade_ddl.index(
        "IMPORT_OUTBOX_DOWNGRADE_ATTEMPTS_EXCEED_THREE"
    ) < downgrade_ddl.index(
        "DROP CONSTRAINT ck_import_dispatch_outbox_attempt_count"
    )
    assert downgrade_ddl.index(
        "DROP CONSTRAINT ck_import_dispatch_outbox_attempt_count"
    ) < downgrade_ddl.index("ALTER COLUMN attempt_count TYPE INTEGER")


def test_import_outbox_retry_attempt_count_column_is_bigint(
    migrated_connection: Connection,
) -> None:
    columns = {
        item["name"]: item
        for item in inspect(migrated_connection).get_columns("import_dispatch_outbox")
    }

    assert isinstance(columns["attempt_count"]["type"], BigInteger)


def test_import_outbox_retry_constraint_is_non_negative(
    migrated_connection: Connection,
) -> None:
    definition = migrated_connection.scalar(
        text(
            """SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conname = 'ck_import_dispatch_outbox_attempt_count'"""
        )
    )

    assert isinstance(definition, str)
    assert "attempt_count >= 0" in definition
    assert "attempt_count <= 3" not in definition


def test_claim_due_dispatches_persists_past_integer_limit_without_batch_rollback(
    migrated_connection: Connection,
) -> None:
    now = datetime.now(UTC)
    dispatch_ids: list[UUID] = []
    try:
        first_id = _insert_pending_dispatch(
            migrated_connection,
            now=now,
            attempt_count=2_147_483_647,
        )
        dispatch_ids.append(first_id)
        second_id = _insert_pending_dispatch(
            migrated_connection,
            now=now + timedelta(microseconds=1),
            attempt_count=7,
        )
        dispatch_ids.append(second_id)

        with Session(bind=migrated_connection, expire_on_commit=False) as session:
            with session.begin():
                claimed = ImportRepository(session).claim_due_dispatches(
                    now=now + timedelta(seconds=1),
                    lease_duration=timedelta(seconds=60),
                    limit=2,
                )
            assert {item.id for item in claimed} == {first_id, second_id}

        persisted_rows = migrated_connection.execute(
            text(
                """SELECT id, attempt_count
                FROM import_dispatch_outbox
                WHERE id IN (:first_id, :second_id)"""
            ),
            {"first_id": first_id, "second_id": second_id},
        ).tuples().all()
        persisted = {
            dispatch_id: attempt_count
            for dispatch_id, attempt_count in persisted_rows
        }
        assert persisted == {
            first_id: 2_147_483_648,
            second_id: 8,
        }
    finally:
        _delete_dispatches(migrated_connection, dispatch_ids)


def test_downgrade_rejects_outbox_count_above_integer_limit_before_type_change(
    alembic_config: Config,
    migrated_connection: Connection,
) -> None:
    now = datetime.now(UTC)
    dispatch_id = _insert_pending_dispatch(
        migrated_connection,
        now=now,
        attempt_count=2_147_483_648,
    )

    try:
        with pytest.raises(
            DBAPIError,
            match="IMPORT_OUTBOX_DOWNGRADE_ATTEMPTS_EXCEED_THREE",
        ):
            command.downgrade(alembic_config, "0006_import_jobs")

        assert migrated_connection.scalar(
            text(
                """SELECT data_type
                FROM information_schema.columns
                WHERE table_name = 'import_dispatch_outbox'
                  AND column_name = 'attempt_count'"""
            )
        ) == "bigint"
        assert migrated_connection.scalar(
            text(
                """SELECT attempt_count
                FROM import_dispatch_outbox
                WHERE id = :dispatch_id"""
            ),
            {"dispatch_id": dispatch_id},
        ) == 2_147_483_648

        _restore_dispatch_attempt_count(migrated_connection, dispatch_id)
        command.downgrade(alembic_config, "0006_import_jobs")
        assert migrated_connection.scalar(
            text(
                """SELECT data_type
                FROM information_schema.columns
                WHERE table_name = 'import_dispatch_outbox'
                  AND column_name = 'attempt_count'"""
            )
        ) == "integer"
        downgraded_definition = migrated_connection.scalar(
            text(
                """SELECT pg_get_constraintdef(oid)
                FROM pg_constraint
                WHERE conname = 'ck_import_dispatch_outbox_attempt_count'"""
            )
        )
        assert isinstance(downgraded_definition, str)
        assert "attempt_count >= 0" in downgraded_definition
        assert "attempt_count <= 3" in downgraded_definition
        migrated_connection.commit()
        command.upgrade(alembic_config, REVISION)
    finally:
        _restore_dispatch_attempt_count(migrated_connection, dispatch_id)


def test_import_outbox_retry_migration_round_trips(
    alembic_config: Config,
) -> None:
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "0006_import_jobs")
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")


def _insert_pending_dispatch(
    connection: Connection,
    *,
    now: datetime,
    attempt_count: int,
) -> UUID:
    account_id, batch_id, job_id, dispatch_id = (uuid4() for _ in range(4))
    with Session(bind=connection, expire_on_commit=False) as session:
        with session.begin():
            session.add(
                Account(
                    id=account_id,
                    email_normalized=f"outbox-migration-{account_id}@example.test",
                    password_hash="test-only-password-hash",
                )
            )
            # These models expose scalar FK ids rather than ORM relationships. Flush each
            # parent stage explicitly so the real PostgreSQL FK order is exercised.
            session.flush()
            session.add(
                UploadBatch(
                    id=batch_id,
                    snapshot_id=uuid4(),
                    account_id=account_id,
                    source_platform="1688",
                    supplier_product_id=f"migration-{batch_id}",
                    idempotency_key=f"batch-{batch_id}",
                    request_digest="b" * 64,
                    status=UploadBatchStatus.CONFIRMED,
                    item_count=1,
                    total_byte_size=1,
                    cleanup_after=now + timedelta(days=7),
                )
            )
            session.flush()
            session.add(
                ImportJob(
                    id=job_id,
                    account_id=account_id,
                    upload_batch_id=batch_id,
                    idempotency_key=f"job-{job_id}",
                    request_digest="a" * 64,
                    manifest_schema_version="1.1",
                    manifest_semantic_digest="c" * 64,
                    manifest_json={"schema_version": "1.1"},
                    status=ImportJobStatus.QUEUED,
                )
            )
            session.flush()
            session.add(
                ImportDispatchOutbox(
                    id=dispatch_id,
                    account_id=account_id,
                    import_job_id=job_id,
                    dispatch_generation=1,
                    task_id=f"import:{job_id}:" + "c" * 64 + ":1",
                    attempt_count=attempt_count,
                    next_attempt_at=now - timedelta(seconds=1),
                    created_at=now,
                )
            )
            session.flush()
    return dispatch_id


def _delete_dispatches(connection: Connection, dispatch_ids: list[UUID]) -> None:
    connection.rollback()
    for dispatch_id in dispatch_ids:
        connection.execute(
            text("DELETE FROM import_dispatch_outbox WHERE id = :dispatch_id"),
            {"dispatch_id": dispatch_id},
        )
    connection.commit()


def _restore_dispatch_attempt_count(
    connection: Connection,
    dispatch_id: UUID,
) -> None:
    connection.rollback()
    connection.execute(
        text(
            """UPDATE import_dispatch_outbox
            SET attempt_count = 3
            WHERE id = :dispatch_id"""
        ),
        {"dispatch_id": dispatch_id},
    )
    connection.commit()
