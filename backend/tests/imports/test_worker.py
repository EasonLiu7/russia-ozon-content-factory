from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from app.modules.audit.service import AuditService
from app.modules.catalog.service import CatalogSnapshotService
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob
from app.modules.imports.repository import ImportRepository
from app.modules.imports.service import ImportService
from app.modules.storage.repository import UploadBatchRepository
from tests.imports.test_create_import import _request_with_seeded_batch


pytest_plugins = (
    "tests.accounts.conftest",
    "tests.imports.test_create_import",
)

NOW = datetime(2026, 7, 25, 12, 0, tzinfo=UTC)


@pytest.fixture()
def queued_job(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> ImportJob:
    response = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "worker-job"},
        json=_request_with_seeded_batch(client, valid_request),
    )
    assert response.status_code == 201
    job_id = UUID(response.json()["id"])
    confirmed = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers={**auth_headers, "Idempotency-Key": "worker-confirm"},
    )
    assert confirmed.status_code == 202
    with client.app.state.container.session_factory() as session:
        job = session.get(ImportJob, job_id)
        assert job is not None
        return job


@pytest.fixture()
def import_service(client: TestClient) -> ImportService:
    factory = client.app.state.container.session_factory
    session = factory()
    return ImportService(
        session=session,
        repository=ImportRepository(session),
        upload_batch_repository=UploadBatchRepository(session),
        audit_service=AuditService(),
        session_factory=factory,
        catalog_service=CatalogSnapshotService(factory),
    )


def test_worker_creates_snapshot_and_succeeds(
    client: TestClient, import_service: ImportService, queued_job: ImportJob
) -> None:
    result = import_service.run_job(job_id=queued_job.id, now=NOW)

    assert result.status is ImportJobStatus.SUCCEEDED
    assert result.snapshot_id is not None
    assert result.snapshot_reused is False
    with client.app.state.container.session_factory() as session:
        stored = session.get(ImportJob, queued_job.id)
        assert stored is not None
        assert stored.attempt_count == 1
        assert stored.processing_lease_until is None


def test_duplicate_worker_message_returns_terminal_result(
    client: TestClient, import_service: ImportService, queued_job: ImportJob
) -> None:
    first = import_service.run_job(job_id=queued_job.id, now=NOW)
    result = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=1))

    assert result.status is ImportJobStatus.SUCCEEDED
    assert result.snapshot_id == first.snapshot_id
    with client.app.state.container.session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(ImportJob).where(ImportJob.id == queued_job.id)
        ) == 1


def test_transient_failure_schedules_next_generation(
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_once(**_kwargs: object) -> object:
        raise OperationalError("statement", {}, _TransientDatabaseError())

    monkeypatch.setattr(import_service.catalog_service, "persist_or_reuse_snapshot", fail_once)

    result = import_service.run_job(job_id=queued_job.id, now=NOW)

    assert result.status is ImportJobStatus.FAILED_RETRYABLE
    assert result.next_retry_at == NOW + timedelta(seconds=5)
    with client.app.state.container.session_factory() as session:
        generations = list(
            session.scalars(
                select(ImportDispatchOutbox.dispatch_generation)
                .where(ImportDispatchOutbox.import_job_id == queued_job.id)
                .order_by(ImportDispatchOutbox.dispatch_generation)
            )
        )
        assert generations == [1, 2]
        retry_dispatch = session.scalar(
            select(ImportDispatchOutbox).where(
                ImportDispatchOutbox.import_job_id == queued_job.id,
                ImportDispatchOutbox.dispatch_generation == 2,
            )
        )
        assert retry_dispatch is not None
        assert retry_dispatch.next_attempt_at is not None
        assert retry_dispatch.next_attempt_at.replace(tzinfo=UTC) == NOW + timedelta(seconds=5)


def test_third_transient_failure_is_blocked_without_new_generation(
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(**_kwargs: object) -> object:
        raise OperationalError("statement", {}, _TransientDatabaseError())

    monkeypatch.setattr(import_service.catalog_service, "persist_or_reuse_snapshot", fail)
    first = import_service.run_job(job_id=queued_job.id, now=NOW)
    assert first.status is ImportJobStatus.FAILED_RETRYABLE
    second = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=5))
    assert second.status is ImportJobStatus.FAILED_RETRYABLE
    final = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=35))

    assert final.status is ImportJobStatus.FAILED_BLOCKED
    assert final.error is not None and final.error.code == "IMPORT_RETRY_EXHAUSTED"
    with client.app.state.container.session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(ImportDispatchOutbox).where(
                ImportDispatchOutbox.import_job_id == queued_job.id
            )
        ) == 3


class _TransientDatabaseError(Exception):
    sqlstate = "40P01"
