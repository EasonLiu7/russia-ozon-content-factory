from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from tests.postgresql_safety import (
    PostgreSQLTestTarget,
    require_destructive_postgresql_test_target,
    verify_live_postgresql_test_identity,
)

from app.modules.accounts.models import Account
from app.modules.catalog.models import CaptureSnapshot, SourceProduct, SnapshotStatus
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob, ImportJobTransition
from app.modules.storage.models import UploadBatch, UploadBatchStatus


class MutableWorkerClock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value

    def advance(self, duration: timedelta) -> None:
        self.value += duration


@pytest.fixture()
def worker_clock() -> MutableWorkerClock:
    return MutableWorkerClock(datetime(2026, 7, 25, 12, 0, tzinfo=UTC))


@pytest.fixture(scope="module")
def import_database() -> Iterator[sessionmaker[Session]]:
    if os.environ.get("MIGRATION_TEST_DATABASE_URL") is None:
        pytest.skip("PostgreSQL import tests require MIGRATION_TEST_DATABASE_URL")
    target: PostgreSQLTestTarget = require_destructive_postgresql_test_target()
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", target.url)
    engine: Engine = create_engine(target.url)
    setup_complete = False
    try:
        with engine.connect() as connection:
            verify_live_postgresql_test_identity(connection, target)
        command.upgrade(config, "head")
        setup_complete = True
        yield sessionmaker(bind=engine, expire_on_commit=False)
    finally:
        engine.dispose()
        if setup_complete:
            command.downgrade(config, "base")


@pytest.fixture()
def import_job(import_database: sessionmaker[Session]) -> ImportJob:
    account_id = uuid4()
    batch_id = uuid4()
    now = datetime.now(UTC)
    with import_database.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"imports-{account_id}@example.test",
                password_hash="test-only-password-hash",
            )
        )
        session.add(
            UploadBatch(
                id=batch_id,
                snapshot_id=uuid4(),
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="123456",
                idempotency_key=f"batch-{uuid4()}",
                request_digest="c" * 64,
                status=UploadBatchStatus.CONFIRMED,
                item_count=1,
                total_byte_size=1,
                cleanup_after=now + timedelta(days=7),
            )
        )
        session.flush()
        assert session.get(Account, account_id) is not None
        assert session.get(UploadBatch, batch_id) is not None

    job = ImportJob(
        id=uuid4(),
        account_id=account_id,
        upload_batch_id=batch_id,
        idempotency_key=f"import-{uuid4()}",
        request_digest="a" * 64,
        manifest_schema_version="1.1",
        manifest_semantic_digest="b" * 64,
        manifest_json={"schema_version": "1.1"},
        status=ImportJobStatus.QUEUED,
    )
    with import_database.begin() as session:
        session.add(job)
    return job


@pytest.fixture()
def succeeded_job(import_database: sessionmaker[Session], import_job: ImportJob) -> ImportJob:
    with import_database.begin() as session:
        stored = session.get(ImportJob, import_job.id)
        assert stored is not None
        source_product_id = uuid4()
        session.add(
            SourceProduct(
                id=source_product_id,
                account_id=stored.account_id,
                source_platform="1688",
                supplier_product_id=f"imports-{source_product_id}",
                canonical_product_url="https://example.test/imports",
            )
        )
        session.flush()
        assert session.get(SourceProduct, source_product_id) is not None

    with import_database.begin() as session:
        stored = session.get(ImportJob, import_job.id)
        assert stored is not None
        batch = session.get(UploadBatch, stored.upload_batch_id)
        assert batch is not None
        session.add(
            CaptureSnapshot(
                id=batch.snapshot_id,
                account_id=stored.account_id,
                source_product_id=source_product_id,
                schema_version="1.1",
                semantic_digest="d" * 64,
                manifest_json={"schema_version": "1.1"},
                status=SnapshotStatus.DRAFT,
                first_captured_at=datetime.now(UTC),
            )
        )
        session.flush()
        stored.snapshot_id = batch.snapshot_id
        stored.snapshot_reused = False
        stored.completed_at = datetime.now(UTC)
        stored.status = ImportJobStatus.SUCCEEDED
    return import_job


@pytest.fixture()
def transition(import_database: sessionmaker[Session], import_job: ImportJob) -> ImportJobTransition:
    event = ImportJobTransition(
        id=uuid4(),
        account_id=import_job.account_id,
        import_job_id=import_job.id,
        from_status=ImportJobStatus.READY_TO_CONFIRM,
        to_status=ImportJobStatus.QUEUED,
        reason_code="IMPORT_CONFIRMED",
        attempt_number=0,
        request_id=f"transition-{uuid4()}",
    )
    with import_database.begin() as session:
        session.add(event)
    return event


def dispatch_for(import_job: ImportJob, *, generation: int) -> ImportDispatchOutbox:
    return ImportDispatchOutbox(
        id=uuid4(),
        account_id=import_job.account_id,
        import_job_id=import_job.id,
        dispatch_generation=generation,
        task_id=(
            f"import:{import_job.id}:{import_job.manifest_semantic_digest}:{generation}"
        ),
    )
