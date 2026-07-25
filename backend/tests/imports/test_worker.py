from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from app.modules.audit.service import AuditService
from app.modules.catalog.models import CaptureSnapshot, SnapshotSku
from app.modules.catalog.service import CatalogSnapshotService
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob
from app.modules.imports.repository import ImportRepository
from app.modules.imports.service import (
    ImportLeaseHeld,
    ImportLeaseLost,
    ImportPreclaimDatabaseUnavailable,
    ImportService,
)
from app.modules.storage.models import UploadBatch, UploadItem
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
        assert first.snapshot_id is not None
        assert session.scalar(
            select(func.count()).select_from(CaptureSnapshot).where(
                CaptureSnapshot.id == first.snapshot_id
            )
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(SnapshotSku).where(
                SnapshotSku.snapshot_id == first.snapshot_id
            )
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


def test_business_contract_failure_is_blocked(
    client: TestClient, import_service: ImportService, queued_job: ImportJob
) -> None:
    with client.app.state.container.session_factory.begin() as session:
        job = session.get(ImportJob, queued_job.id)
        assert job is not None
        job.manifest_json = {"schema_version": "1.0"}

    result = import_service.run_job(job_id=queued_job.id, now=NOW)

    assert result.status is ImportJobStatus.FAILED_BLOCKED
    assert result.error is not None and result.error.code == "IMPORT_CONTRACT_INVALID"


def test_unexpired_lease_is_retried_and_expired_lease_resumes_same_attempt(
    client: TestClient, import_service: ImportService, queued_job: ImportJob
) -> None:
    worker_job, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert worker_job is not None and terminal is None

    with pytest.raises(ImportLeaseHeld):
        import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=1))

    result = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=361))

    assert result.status is ImportJobStatus.SUCCEEDED
    with client.app.state.container.session_factory() as session:
        stored = session.get(ImportJob, queued_job.id)
        assert stored is not None and stored.attempt_count == 1


def test_stale_fence_cannot_advance_after_expired_lease_takeover(
    import_service: ImportService, queued_job: ImportJob
) -> None:
    stale, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert stale is not None and terminal is None
    current, terminal = import_service._start_worker_job(
        job_id=queued_job.id, now=NOW + timedelta(seconds=361)
    )
    assert current is not None and terminal is None

    with pytest.raises(ImportLeaseLost):
        import_service._mark_splitting(worker_job=stale, now=NOW + timedelta(seconds=361))


def test_crash_after_phase_b_resumes_splitting_after_lease_expiry(
    import_service: ImportService, queued_job: ImportJob
) -> None:
    worker_job, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert worker_job is not None and terminal is None
    import_service._validated_worker_manifest(worker_job)
    import_service._mark_splitting(worker_job=worker_job, now=NOW)

    result = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=361))

    assert result.status is ImportJobStatus.SUCCEEDED


def test_t05_interruption_retries_and_resumes_existing_capture_attempt(
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = import_service.catalog_service.persist_or_reuse_snapshot

    def interrupt(**_kwargs: object) -> object:
        raise OperationalError("persist", {}, _TransientDatabaseError())

    monkeypatch.setattr(import_service.catalog_service, "persist_or_reuse_snapshot", interrupt)
    retryable = import_service.run_job(job_id=queued_job.id, now=NOW)
    assert retryable.status is ImportJobStatus.FAILED_RETRYABLE
    monkeypatch.setattr(import_service.catalog_service, "persist_or_reuse_snapshot", original)

    result = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=5))

    assert result.status is ImportJobStatus.SUCCEEDED


def test_t05_persisted_then_c_missing_recovers_without_duplicate_snapshot_or_sku(
    client: TestClient, import_service: ImportService, queued_job: ImportJob
) -> None:
    worker_job, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert worker_job is not None and terminal is None
    manifest = import_service._validated_worker_manifest(worker_job)
    import_service._mark_splitting(worker_job=worker_job, now=NOW)
    persisted = import_service._run_catalog(worker_job=worker_job, manifest=manifest, now=NOW)

    result = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=361))

    assert result.status is ImportJobStatus.SUCCEEDED
    assert result.snapshot_id == persisted.snapshot_id
    with client.app.state.container.session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(CaptureSnapshot).where(
                CaptureSnapshot.id == persisted.snapshot_id
            )
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(SnapshotSku).where(
                SnapshotSku.snapshot_id == persisted.snapshot_id
            )
        ) == 1


def test_preclaim_database_failure_does_not_increment_business_attempt(
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable(**_kwargs: object) -> object:
        raise OperationalError("claim", {}, _TransientDatabaseError())

    monkeypatch.setattr(import_service, "_start_worker_job", unavailable)

    with pytest.raises(ImportPreclaimDatabaseUnavailable):
        import_service.run_job(job_id=queued_job.id, now=NOW)

    with client.app.state.container.session_factory() as session:
        stored = session.get(ImportJob, queued_job.id)
        assert stored is not None and stored.attempt_count == 0


def test_worker_reuses_existing_snapshot_for_a_second_confirmed_batch(
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    auth_headers: dict[str, str],
    valid_request: dict[str, object],
) -> None:
    assert import_service.run_job(job_id=queued_job.id, now=NOW).status is ImportJobStatus.SUCCEEDED
    batch_id = _clone_confirmed_batch(client=client, queued_job=queued_job)
    request = _request_with_seeded_batch(client, valid_request)
    request["upload_batch_id"] = str(batch_id)
    created = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "worker-reuse"},
        json=request,
    )
    assert created.status_code == 201
    job_id = UUID(created.json()["id"])
    assert client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers={**auth_headers, "Idempotency-Key": "worker-reuse-confirm"},
    ).status_code == 202

    result = import_service.run_job(job_id=job_id, now=NOW + timedelta(seconds=1))

    assert result.status is ImportJobStatus.SUCCEEDED
    assert result.snapshot_reused is True


def _clone_confirmed_batch(*, client: TestClient, queued_job: ImportJob) -> UUID:
    factory = client.app.state.container.session_factory
    with factory.begin() as session:
        source = session.get(UploadBatch, queued_job.upload_batch_id)
        assert source is not None and len(source.items) == 1
        source_item = source.items[0]
        clone = UploadBatch(
            id=UUID(int=queued_job.upload_batch_id.int + 1),
            snapshot_id=UUID(int=source.snapshot_id.int + 1),
            account_id=source.account_id,
            source_platform=source.source_platform,
            supplier_product_id=source.supplier_product_id,
            idempotency_key="worker-reuse-batch",
            request_digest="f" * 64,
            status=source.status,
            item_count=source.item_count,
            total_byte_size=source.total_byte_size,
            cleanup_after=source.cleanup_after,
            confirmed_at=source.confirmed_at,
        )
        clone.items = [
            UploadItem(
                id=UUID(int=source_item.id.int + 1),
                client_id=source_item.client_id,
                object_key=f"worker-reuse/{clone.id}",
                original_filename=source_item.original_filename,
                content_type=source_item.content_type,
                byte_size=source_item.byte_size,
                sha256_hex=source_item.sha256_hex,
                checksum_sha256_base64=source_item.checksum_sha256_base64,
                status=source_item.status,
                confirmed_at=source_item.confirmed_at,
            )
        ]
        session.add(clone)
        return clone.id


class _TransientDatabaseError(Exception):
    sqlstate = "40P01"
