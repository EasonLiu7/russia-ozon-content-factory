from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError, TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.imports.enums import ImportErrorCode, ImportJobStatus
from app.modules.imports.models import ImportJob
from app.modules.imports.repository import ImportRepository
from app.modules.imports.state_machine import (
    ImportFailure,
    classify_import_error,
    ensure_transition_allowed,
    retry_delay,
)
from app.modules.storage.models import UploadBatch, UploadBatchStatus


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ImportJobStatus.UPLOADING, ImportJobStatus.READY_TO_CONFIRM),
        (ImportJobStatus.READY_TO_CONFIRM, ImportJobStatus.QUEUED),
        (ImportJobStatus.QUEUED, ImportJobStatus.VALIDATING),
        (ImportJobStatus.VALIDATING, ImportJobStatus.SPLITTING_SKUS),
        (ImportJobStatus.SPLITTING_SKUS, ImportJobStatus.SUCCEEDED),
        (ImportJobStatus.FAILED_RETRYABLE, ImportJobStatus.QUEUED),
    ],
)
def test_allowed_transition(current: ImportJobStatus, target: ImportJobStatus) -> None:
    ensure_transition_allowed(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ImportJobStatus.SUCCEEDED, ImportJobStatus.QUEUED),
        (ImportJobStatus.FAILED_BLOCKED, ImportJobStatus.QUEUED),
        (ImportJobStatus.UPLOADING, ImportJobStatus.QUEUED),
    ],
)
def test_disallowed_transition_raises_value_error(
    current: ImportJobStatus, target: ImportJobStatus
) -> None:
    with pytest.raises(ValueError):
        ensure_transition_allowed(current, target)


def test_retry_delays_are_bounded() -> None:
    assert retry_delay(1) == timedelta(seconds=5)
    assert retry_delay(2) == timedelta(seconds=30)
    assert retry_delay(3) is None
    assert retry_delay(0) is None
    assert retry_delay(4) is None


def test_classify_only_explicit_temporary_infrastructure_errors_as_retryable() -> None:
    database_error = OperationalError(
        "SELECT 1", {}, _DatabaseDriverError(sqlstate="40P01")
    )

    assert classify_import_error(database_error) == ImportFailure(
        code=ImportErrorCode.DATABASE_TEMPORARILY_UNAVAILABLE,
        retryable=True,
    )
    assert classify_import_error(ValueError("invalid manifest")) == ImportFailure(
        code=ImportErrorCode.IMPORT_CONTRACT_INVALID,
        retryable=False,
    )


def test_classify_transient_database_connection_invalidation_and_timeout_as_retryable() -> None:
    invalidated = OperationalError("SELECT 1", {}, _DatabaseDriverError())
    invalidated.connection_invalidated = True

    assert classify_import_error(invalidated) == ImportFailure(
        code=ImportErrorCode.DATABASE_TEMPORARILY_UNAVAILABLE,
        retryable=True,
    )
    assert classify_import_error(SQLAlchemyTimeoutError("pool", {}, TimeoutError())) == ImportFailure(
        code=ImportErrorCode.DATABASE_TEMPORARILY_UNAVAILABLE,
        retryable=True,
    )


@pytest.mark.parametrize("sqlstate", ["28P01", "3D000", "42601", None])
def test_classify_permanent_or_unknown_operational_error_as_blocked(sqlstate: str | None) -> None:
    failure = classify_import_error(OperationalError("SELECT 1", {}, _DatabaseDriverError(sqlstate)))

    assert failure == ImportFailure(
        code=ImportErrorCode.IMPORT_CONTRACT_INVALID,
        retryable=False,
    )


def test_classify_preserves_stable_import_error_code_without_message() -> None:
    failure = classify_import_error(ImportErrorCode.IMPORT_ASSET_MISMATCH)

    assert failure == ImportFailure(
        code=ImportErrorCode.IMPORT_ASSET_MISMATCH,
        retryable=False,
    )
    assert tuple(failure.__dataclass_fields__) == ("code", "retryable")


def test_classify_recalculates_retryability_for_incoming_failure() -> None:
    supplied = ImportFailure(ImportErrorCode.IMPORT_CONTRACT_INVALID, retryable=True)

    assert classify_import_error(supplied) == ImportFailure(
        code=ImportErrorCode.IMPORT_CONTRACT_INVALID,
        retryable=False,
    )


def test_repository_never_reads_another_accounts_job(
    repository: ImportRepository, other_account_job: ImportJob
) -> None:
    assert repository.job_by_id(
        account_id=uuid4(), job_id=other_account_job.id, for_update=False
    ) is None


def test_repository_never_reads_another_accounts_job_by_idempotency_key(
    repository: ImportRepository, other_account_job: ImportJob
) -> None:
    assert repository.job_by_idempotency_key(
        account_id=uuid4(),
        idempotency_key=other_account_job.idempotency_key,
        for_update=False,
    ) is None


def test_repository_job_by_id_compiles_a_row_lock_when_requested() -> None:
    session = _StatementCapturingSession()
    repository = ImportRepository(cast(Session, session))

    repository.job_by_id(account_id=uuid4(), job_id=uuid4(), for_update=True)

    assert "FOR UPDATE" in str(session.statement.compile(dialect=postgresql.dialect()))


def test_repository_job_by_idempotency_key_compiles_a_row_lock_when_requested() -> None:
    session = _StatementCapturingSession()
    repository = ImportRepository(cast(Session, session))

    repository.job_by_idempotency_key(
        account_id=uuid4(),
        idempotency_key="idempotency-key",
        for_update=True,
    )

    assert "FOR UPDATE" in str(session.statement.compile(dialect=postgresql.dialect()))


def test_repository_appends_transition_and_updates_job_status(
    repository: ImportRepository, other_account_job: ImportJob
) -> None:
    now = datetime.now(UTC)

    transition = repository.append_transition(
        job=other_account_job,
        target=ImportJobStatus.VALIDATING,
        reason_code="WORKER_STARTED",
        request_id="request-1",
        now=now,
    )

    assert other_account_job.status is ImportJobStatus.VALIDATING
    assert transition.account_id == other_account_job.account_id
    assert transition.import_job_id == other_account_job.id
    assert transition.from_status is ImportJobStatus.QUEUED
    assert transition.to_status is ImportJobStatus.VALIDATING
    assert transition.attempt_number == other_account_job.attempt_count
    assert transition.request_id == "request-1"
    assert transition.created_at == now


def test_repository_adds_deterministic_dispatch(
    repository: ImportRepository, other_account_job: ImportJob
) -> None:
    now = datetime.now(UTC)
    task_id = (
        f"import:{other_account_job.id}:{other_account_job.manifest_semantic_digest}:1"
    )

    dispatch = repository.add_dispatch(
        job=other_account_job,
        generation=1,
        task_id=task_id,
        now=now,
    )

    assert dispatch.account_id == other_account_job.account_id
    assert dispatch.import_job_id == other_account_job.id
    assert dispatch.dispatch_generation == 1
    assert dispatch.task_id == task_id
    assert dispatch.created_at == now
    assert dispatch.next_attempt_at == now


@pytest.fixture()
def repository(import_repository_context: tuple[Session, UUID, ImportJob]) -> ImportRepository:
    session, _, _ = import_repository_context
    return ImportRepository(session)


@pytest.fixture()
def other_account_job(import_repository_context: tuple[Session, UUID, ImportJob]) -> ImportJob:
    _, _, job = import_repository_context
    return job


@pytest.fixture()
def import_repository_context() -> tuple[Session, UUID, ImportJob]:
    return _seeded_import_session()


def _seeded_import_session() -> tuple[Session, UUID, ImportJob]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    account_id = uuid4()
    batch_id = uuid4()
    now = datetime.now(UTC)
    session.add(
        Account(
            id=account_id,
            email_normalized=f"imports-repository-{account_id}@example.test",
            password_hash="test-only-password-hash",
        )
    )
    session.add(
        UploadBatch(
            id=batch_id,
            snapshot_id=uuid4(),
            account_id=account_id,
            source_platform="1688",
            supplier_product_id="repository-product",
            idempotency_key=f"repository-batch-{batch_id}",
            request_digest="a" * 64,
            status=UploadBatchStatus.CONFIRMED,
            item_count=1,
            total_byte_size=1,
            cleanup_after=now + timedelta(days=7),
        )
    )
    job = ImportJob(
        id=uuid4(),
        account_id=account_id,
        upload_batch_id=batch_id,
        idempotency_key=f"repository-job-{uuid4()}",
        request_digest="b" * 64,
        manifest_schema_version="1.1",
        manifest_semantic_digest="c" * 64,
        manifest_json={"schema_version": "1.1"},
        status=ImportJobStatus.QUEUED,
    )
    session.add(job)
    session.commit()
    return session, account_id, job


class _DatabaseDriverError(Exception):
    def __init__(self, sqlstate: str | None = None) -> None:
        self.sqlstate = sqlstate


class _StatementCapturingSession:
    statement: object

    def scalar(self, statement: object) -> None:
        self.statement = statement
        return None
