from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.catalog.models import CaptureAttempt, CaptureOutcome, SourceProduct
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob, ImportJobTransition
from app.modules.storage.models import UploadBatch, UploadBatchStatus
from tests.imports.conftest import dispatch_for


def test_terminal_import_job_cannot_return_to_queued(
    import_database: sessionmaker[Session], succeeded_job: ImportJob
) -> None:
    with pytest.raises(ProgrammingError, match="IMPORT_JOB_TERMINAL"):
        with import_database.begin() as session:
            job = session.get(ImportJob, succeeded_job.id)
            assert job is not None
            job.status = ImportJobStatus.QUEUED


def test_transition_history_rejects_update(
    import_database: sessionmaker[Session], transition: ImportJobTransition
) -> None:
    with pytest.raises(ProgrammingError, match="IMPORT_TRANSITION_APPEND_ONLY"):
        with import_database.begin() as session:
            stored = session.get(ImportJobTransition, transition.id)
            assert stored is not None
            stored.reason_code = "rewritten"


def test_outbox_generation_is_unique_per_job(
    import_database: sessionmaker[Session], import_job: ImportJob
) -> None:
    first = dispatch_for(import_job, generation=1)
    second = dispatch_for(import_job, generation=1)
    with pytest.raises(IntegrityError):
        with import_database.begin() as session:
            session.add_all([first, second])


def test_postgresql_rejects_cross_account_upload_batch_reference(
    import_database: sessionmaker[Session], import_job: ImportJob
) -> None:
    other_account_id = uuid4()
    other_batch_id = uuid4()
    now = datetime.now(UTC)
    cross_account_job = _import_job(
        import_job.account_id, other_batch_id, idempotency_key="cross-account"
    )
    with pytest.raises(IntegrityError):
        with import_database.begin() as session:
            session.add(
                Account(
                    id=other_account_id,
                    email_normalized=f"other-{other_account_id}@example.test",
                    password_hash="test-only-password-hash",
                )
            )
            session.add(
                UploadBatch(
                    id=other_batch_id,
                    snapshot_id=uuid4(),
                    account_id=other_account_id,
                    source_platform="1688",
                    supplier_product_id="123456",
                    idempotency_key=f"other-batch-{uuid4()}",
                    request_digest="c" * 64,
                    status=UploadBatchStatus.CONFIRMED,
                    item_count=1,
                    total_byte_size=1,
                    cleanup_after=now + timedelta(days=7),
                )
            )
            session.add(cross_account_job)


def test_postgresql_rejects_cross_account_capture_attempt_reference(
    import_database: sessionmaker[Session], import_job: ImportJob
) -> None:
    other_account_id = uuid4()
    own_batch_id = uuid4()
    other_batch_id = uuid4()
    source_product_id = uuid4()
    cross_account_attempt_id = uuid4()
    now = datetime.now(UTC)
    job = _import_job(import_job.account_id, own_batch_id, idempotency_key="own-batch")
    job.catalog_attempt_id = cross_account_attempt_id
    with pytest.raises(IntegrityError):
        with import_database.begin() as session:
            session.add_all(
                [
                    UploadBatch(
                        id=own_batch_id,
                        snapshot_id=uuid4(),
                        account_id=import_job.account_id,
                        source_platform="1688",
                        supplier_product_id="own-batch",
                        idempotency_key=f"own-batch-{uuid4()}",
                        request_digest="c" * 64,
                        status=UploadBatchStatus.CONFIRMED,
                        item_count=1,
                        total_byte_size=1,
                        cleanup_after=now + timedelta(days=7),
                    ),
                    Account(
                        id=other_account_id,
                        email_normalized=f"attempt-{other_account_id}@example.test",
                        password_hash="test-only-password-hash",
                    ),
                    UploadBatch(
                        id=other_batch_id,
                        snapshot_id=uuid4(),
                        account_id=other_account_id,
                        source_platform="1688",
                        supplier_product_id="other-batch",
                        idempotency_key=f"attempt-batch-{uuid4()}",
                        request_digest="d" * 64,
                        status=UploadBatchStatus.CONFIRMED,
                        item_count=1,
                        total_byte_size=1,
                        cleanup_after=now + timedelta(days=7),
                    ),
                    SourceProduct(
                        id=source_product_id,
                        account_id=other_account_id,
                        source_platform="1688",
                        supplier_product_id="other-product",
                        canonical_product_url="https://example.test/other-product",
                    ),
                    CaptureAttempt(
                        id=cross_account_attempt_id,
                        account_id=other_account_id,
                        source_product_id=source_product_id,
                        upload_batch_id=other_batch_id,
                        captured_at=now,
                        collector_version="test",
                        submitted_manifest_digest="e" * 64,
                        outcome=CaptureOutcome.PENDING,
                    ),
                    job,
                ]
            )


@pytest.mark.parametrize(
    ("attribute", "value"),
    [
        ("manifest_json", {"schema_version": "1.1", "changed": True}),
        ("request_digest", "e" * 64),
    ],
)
def test_postgresql_rejects_immutable_import_manifest_fields(
    import_database: sessionmaker[Session],
    import_job: ImportJob,
    attribute: str,
    value: object,
) -> None:
    with pytest.raises(ProgrammingError, match="IMPORT_JOB_IMMUTABLE"):
        with import_database.begin() as session:
            stored = session.get(ImportJob, import_job.id)
            assert stored is not None
            setattr(stored, attribute, value)


def test_transition_history_rejects_delete(
    import_database: sessionmaker[Session], transition: ImportJobTransition
) -> None:
    with pytest.raises(ProgrammingError, match="IMPORT_TRANSITION_APPEND_ONLY"):
        with import_database.begin() as session:
            stored = session.get(ImportJobTransition, transition.id)
            assert stored is not None
            session.delete(stored)


def test_sqlite_rejects_duplicate_import_batch_within_account() -> None:
    factory, account_id, batch_id = _sqlite_factory_with_import_parent()
    first = _import_job(account_id, batch_id, idempotency_key="first")
    second = _import_job(account_id, batch_id, idempotency_key="second")

    with pytest.raises(IntegrityError):
        with factory.begin() as session:
            session.add_all([first, second])


def test_sqlite_rejects_duplicate_outbox_task_id() -> None:
    factory, account_id, batch_id = _sqlite_factory_with_import_parent()
    job = _import_job(account_id, batch_id, idempotency_key="outbox")
    task_id = f"import:{job.id}:{job.manifest_semantic_digest}:1"
    first = ImportDispatchOutbox(
        id=uuid4(), account_id=account_id, import_job_id=job.id,
        dispatch_generation=1, task_id=task_id,
    )
    second = ImportDispatchOutbox(
        id=uuid4(), account_id=account_id, import_job_id=job.id,
        dispatch_generation=2, task_id=task_id,
    )

    with pytest.raises(IntegrityError):
        with factory.begin() as session:
            session.add(job)
            session.add_all([first, second])


def test_sqlite_rejects_retryable_job_without_next_retry_at() -> None:
    factory, account_id, batch_id = _sqlite_factory_with_import_parent()
    retryable = _import_job(
        account_id,
        batch_id,
        idempotency_key="retryable",
        status=ImportJobStatus.FAILED_RETRYABLE,
        last_error_code="DATABASE_TEMPORARILY_UNAVAILABLE",
    )

    with pytest.raises(IntegrityError):
        with factory.begin() as session:
            session.add(retryable)


def test_sqlite_rejects_succeeded_job_without_snapshot_result() -> None:
    factory, account_id, batch_id = _sqlite_factory_with_import_parent()
    succeeded = _import_job(
        account_id,
        batch_id,
        idempotency_key="succeeded-without-result",
        status=ImportJobStatus.SUCCEEDED,
    )

    with pytest.raises(IntegrityError):
        with factory.begin() as session:
            session.add(succeeded)


def _sqlite_factory_with_import_parent() -> tuple[sessionmaker[Session], UUID, UUID]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    account_id = uuid4()
    batch_id = uuid4()
    now = datetime.now(UTC)
    with factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"sqlite-{account_id}@example.test",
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
                idempotency_key=f"sqlite-batch-{batch_id}",
                request_digest="a" * 64,
                status=UploadBatchStatus.CONFIRMED,
                item_count=1,
                total_byte_size=1,
                cleanup_after=now + timedelta(days=7),
            )
        )
    return factory, account_id, batch_id


def _import_job(
    account_id: UUID,
    batch_id: UUID,
    *,
    idempotency_key: str,
    status: ImportJobStatus = ImportJobStatus.QUEUED,
    last_error_code: str | None = None,
) -> ImportJob:
    return ImportJob(
        id=uuid4(),
        account_id=account_id,
        upload_batch_id=batch_id,
        idempotency_key=idempotency_key,
        request_digest="a" * 64,
        manifest_schema_version="1.1",
        manifest_semantic_digest="b" * 64,
        manifest_json={"schema_version": "1.1"},
        status=status,
        last_error_code=last_error_code,
    )
