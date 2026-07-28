from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import time
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from botocore.exceptions import ClientError
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import OperationalError, TimeoutError as SQLAlchemyTimeoutError

from app.core.config import Settings
from app.core.container import AppContainer, build_container
from app.modules.accounts.models import Account
from app.modules.audit.service import AuditService
from app.modules.catalog.canonicalization import canonicalize_manifest
from app.modules.catalog.models import Asset, CaptureSnapshot, SnapshotSku
from app.modules.catalog.service import CatalogSnapshotService, SnapshotResult
from app.modules.imports.enums import ImportJobStatus, OutboxStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob
from app.modules.imports.repository import ImportRepository
from app.modules.imports.service import (
    ImportLeaseHeld,
    ImportLeaseLost,
    ImportPreclaimDatabaseUnavailable,
    ImportPostclaimDatabaseUnavailable,
    ImportRecoveryExhausted,
    ImportService,
)
from app.modules.imports import tasks as import_tasks
from app.modules.imports.tasks import _retry_lease_recovery, _retry_preclaim
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID
from app.modules.storage.repository import UploadBatchRepository
from app.modules.storage.types import ObjectStorage, original_object_key
from tests.imports.conftest import MutableWorkerClock
from tests.imports.fixtures import request_with_seeded_batch

NOW = datetime(2026, 7, 25, 12, 0, tzinfo=UTC)


def test_clean_celery_worker_bootstrap_registers_foreign_key_target_models() -> None:
    backend_root = Path(__file__).resolve().parents[2]
    script = """
from app.celery_app import celery_app
from app.core.database import Base

celery_app.loader.import_default_modules()
assert "import_jobs" in Base.metadata.tables
assert "accounts" in Base.metadata.tables
list(Base.metadata.sorted_tables)
"""

    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=backend_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


@pytest.fixture()
def queued_job(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> ImportJob:
    response = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "worker-job"},
        json=request_with_seeded_batch(client, valid_request),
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
def import_service(client: TestClient, worker_clock: MutableWorkerClock) -> ImportService:
    factory = client.app.state.container.session_factory
    session = factory()
    return ImportService(
        session=session,
        repository=ImportRepository(session),
        upload_batch_repository=UploadBatchRepository(session),
        audit_service=AuditService(),
        session_factory=factory,
        catalog_service=CatalogSnapshotService(factory),
        clock=worker_clock,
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


def test_worker_keeps_the_legacy_digest_for_an_unambiguous_persisted_manifest(
    import_service: ImportService, queued_job: ImportJob
) -> None:
    worker_job, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert worker_job is not None and terminal is None
    canonical = canonicalize_manifest(worker_job.manifest_json)
    worker_job.manifest_semantic_digest = canonical.legacy_semantic_digest

    manifest = import_service._validated_worker_manifest(worker_job)

    assert manifest == canonical.persisted
    assert worker_job.manifest_semantic_digest == canonical.legacy_semantic_digest


def test_worker_upgrades_an_ambiguous_legacy_digest_before_catalog_lookup(
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker_job, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert worker_job is not None and terminal is None
    ambiguous = deepcopy(worker_job.manifest_json)
    assets = ambiguous["assets"]
    assert isinstance(assets, list)
    png_asset = deepcopy(assets[0])
    png_asset.update(
        {"client_id": "img-2", "filename": "image.png", "content_type": "image/png"}
    )
    assets.append(png_asset)
    canonical = canonicalize_manifest(ambiguous)
    worker_job.manifest_json = canonical.persisted
    worker_job.manifest_semantic_digest = canonical.legacy_semantic_digest
    seen_digests: list[str] = []

    def begin_capture(*, account_id: UUID, command) -> UUID:
        assert account_id == worker_job.account_id
        seen_digests.append(command.submitted_manifest_digest)
        return uuid4()

    def persist_snapshot(*, account_id: UUID, attempt_id: UUID, manifest: object) -> SnapshotResult:
        assert account_id == worker_job.account_id
        assert manifest == canonical.persisted
        return SnapshotResult(attempt_id=attempt_id, snapshot_id=uuid4(), reused=False)

    monkeypatch.setattr(import_service.catalog_service, "get_or_begin_attempt", begin_capture)
    monkeypatch.setattr(import_service.catalog_service, "persist_or_reuse_snapshot", persist_snapshot)
    monkeypatch.setattr(
        import_service.catalog_service, "finish_attempt_idempotently", lambda **_kwargs: None
    )
    monkeypatch.setattr(import_service, "_ensure_batch_matches_manifest", lambda **_kwargs: None)

    manifest = import_service._validated_worker_manifest(worker_job)
    import_service._mark_splitting(worker_job=worker_job, now=NOW)
    import_service._run_catalog(worker_job=worker_job, manifest=manifest, now=NOW)

    assert worker_job.manifest_semantic_digest == canonical.semantic_digest
    assert seen_digests == [canonical.semantic_digest]


def test_heartbeat_uses_advancing_clock_and_monotonically_extends_lease(
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    worker_clock: MutableWorkerClock,
) -> None:
    worker_job, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert worker_job is not None and terminal is None
    with client.app.state.container.session_factory() as session:
        before = session.get(ImportJob, queued_job.id)
        assert before is not None and before.processing_lease_until is not None
        previous_lease = before.processing_lease_until.replace(tzinfo=UTC)

    worker_clock.advance(timedelta(seconds=10))
    import_service._renew_lease(worker_job=worker_job, now=NOW)

    with client.app.state.container.session_factory() as session:
        renewed = session.get(ImportJob, queued_job.id)
        assert renewed is not None and renewed.processing_lease_until is not None
        assert renewed.heartbeat_at is not None
        assert renewed.heartbeat_at.replace(tzinfo=UTC) == NOW + timedelta(seconds=10)
        assert renewed.processing_lease_until.replace(tzinfo=UTC) > previous_lease


def test_worker_uses_configured_processing_lease_for_start_split_and_renewal(
    client: TestClient,
    queued_job: ImportJob,
    worker_clock: MutableWorkerClock,
) -> None:
    factory = client.app.state.container.session_factory
    session = factory()
    service = ImportService(
        session=session,
        repository=ImportRepository(session),
        upload_batch_repository=UploadBatchRepository(session),
        audit_service=AuditService(),
        session_factory=factory,
        catalog_service=CatalogSnapshotService(factory),
        clock=worker_clock,
        processing_lease_seconds=601,
    )
    try:
        worker_job, terminal = service._start_worker_job(job_id=queued_job.id, now=NOW)
        assert worker_job is not None and terminal is None
        assert worker_job.lease_until == NOW + timedelta(seconds=601)

        worker_clock.advance(timedelta(seconds=10))
        service._mark_splitting(worker_job=worker_job, now=NOW)
        assert worker_job.lease_until == NOW + timedelta(seconds=611)

        worker_clock.advance(timedelta(seconds=10))
        service._renew_lease(worker_job=worker_job, now=NOW)
        assert worker_job.lease_until == NOW + timedelta(seconds=621)
    finally:
        session.close()


def test_task_service_builder_injects_worker_container_processing_lease(
    client: TestClient,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    application_container = client.app.state.container
    worker_container = AppContainer(
        settings=application_container.settings.model_copy(
            update={"import_processing_lease_seconds": 601}
        ),
        session_factory=application_container.session_factory,
        redis_client=application_container.redis_client,
        object_storage=application_container.object_storage,
    )
    monkeypatch.setattr(import_tasks, "_worker_container", worker_container)

    service = import_tasks._build_import_service()
    try:
        worker_job, terminal = service._start_worker_job(job_id=queued_job.id, now=NOW)
        assert worker_job is not None and terminal is None
        assert worker_job.lease_until == NOW + timedelta(seconds=601)
    finally:
        import_tasks._close_service_session(service)


@pytest.mark.parametrize("clock_value", [NOW, NOW - timedelta(seconds=30)])
def test_heartbeat_never_moves_back_when_clock_is_equal_or_rolls_back(
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    worker_clock: MutableWorkerClock,
    clock_value: datetime,
) -> None:
    worker_job, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert worker_job is not None and terminal is None
    with client.app.state.container.session_factory() as session:
        before = session.get(ImportJob, queued_job.id)
        assert before is not None and before.processing_lease_until is not None
        previous_lease = before.processing_lease_until.replace(tzinfo=UTC)

    worker_clock.value = clock_value
    import_service._renew_lease(worker_job=worker_job, now=NOW)

    with client.app.state.container.session_factory() as session:
        renewed = session.get(ImportJob, queued_job.id)
        assert renewed is not None and renewed.processing_lease_until is not None
        assert renewed.heartbeat_at is not None
        assert renewed.heartbeat_at.replace(tzinfo=UTC) == NOW
        assert renewed.processing_lease_until.replace(tzinfo=UTC) >= previous_lease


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
        raise RedisConnectionError("broker unavailable")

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
        raise RedisConnectionError("broker unavailable")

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
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = import_service.catalog_service.persist_or_reuse_snapshot

    def interrupt(**_kwargs: object) -> object:
        raise OperationalError("persist", {}, _TransientDatabaseError())

    monkeypatch.setattr(import_service.catalog_service, "persist_or_reuse_snapshot", interrupt)
    failed = import_service.run_job(job_id=queued_job.id, now=NOW)
    assert failed.status is ImportJobStatus.FAILED_RETRYABLE
    with client.app.state.container.session_factory() as session:
        assert session.scalar(
            select(func.count())
            .select_from(ImportDispatchOutbox)
            .where(ImportDispatchOutbox.import_job_id == queued_job.id)
        ) == 2
    monkeypatch.setattr(import_service.catalog_service, "persist_or_reuse_snapshot", original)

    result = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=361))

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
        stored = session.get(ImportJob, queued_job.id)
        assert stored is not None
        assert stored.snapshot_id == persisted.snapshot_id
        assert stored.attempt_count == 1


def test_preclaim_database_failure_does_not_increment_business_attempt(
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable(**_kwargs: object) -> object:
        raise OperationalError("claim", {}, _DatabaseError("08006"))

    monkeypatch.setattr(import_service, "_start_worker_job", unavailable)

    with pytest.raises(ImportPreclaimDatabaseUnavailable):
        import_service.run_job(job_id=queued_job.id, now=NOW)

    with client.app.state.container.session_factory() as session:
        stored = session.get(ImportJob, queued_job.id)
        assert stored is not None and stored.attempt_count == 0


@pytest.mark.parametrize("sqlstate", [None, "40P01", "55P03", "42601", "28P01"])
def test_preclaim_only_classifies_connection_failures(
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
    sqlstate: str | None,
) -> None:
    def unavailable(**_kwargs: object) -> object:
        raise OperationalError("claim", {}, _DatabaseError(sqlstate))

    monkeypatch.setattr(import_service, "_start_worker_job", unavailable)

    if sqlstate is None:
        with pytest.raises(OperationalError):
            import_service.run_job(job_id=queued_job.id, now=NOW)
    else:
        with pytest.raises(OperationalError):
            import_service.run_job(job_id=queued_job.id, now=NOW)


def test_preclaim_connection_sqlstate_is_typed_for_two_transport_retries(
    import_service: ImportService, queued_job: ImportJob, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(**_kwargs: object) -> object:
        raise OperationalError("claim", {}, _DatabaseError("08006"))

    monkeypatch.setattr(import_service, "_start_worker_job", unavailable)

    with pytest.raises(ImportPreclaimDatabaseUnavailable):
        import_service.run_job(job_id=queued_job.id, now=NOW)


def test_preclaim_pool_timeout_is_not_misclassified_as_connection_failure(
    import_service: ImportService, queued_job: ImportJob, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(**_kwargs: object) -> object:
        raise SQLAlchemyTimeoutError("pool", {}, TimeoutError())

    monkeypatch.setattr(import_service, "_start_worker_job", unavailable)

    with pytest.raises(SQLAlchemyTimeoutError):
        import_service.run_job(job_id=queued_job.id, now=NOW)


@pytest.mark.parametrize("phase", ["phase_b", "completion", "failure_recording"])
def test_postclaim_database_failures_signal_lease_recovery(
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
) -> None:
    def unavailable(**_kwargs: object) -> object:
        raise OperationalError("after-claim", {}, _DatabaseError("08006"))

    if phase == "phase_b":
        monkeypatch.setattr(import_service, "_mark_splitting", unavailable)
    elif phase == "completion":
        monkeypatch.setattr(import_service, "_complete_worker_job", unavailable)
    else:
        def invalid_manifest(*_args: object, **_kwargs: object) -> dict[str, object]:
            raise ValueError("business failure")

        monkeypatch.setattr(import_service, "_validated_worker_manifest", invalid_manifest)
        monkeypatch.setattr(import_service, "_record_worker_failure", unavailable)
        with pytest.raises(ImportPostclaimDatabaseUnavailable):
            import_service.run_job(job_id=queued_job.id, now=NOW)
        return

    with pytest.raises(ImportPostclaimDatabaseUnavailable):
        import_service.run_job(job_id=queued_job.id, now=NOW)


def test_matching_postclaim_exhaustion_creates_fenced_business_dispatch(
    client: TestClient, import_service: ImportService, queued_job: ImportJob
) -> None:
    worker_job, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert worker_job is not None and terminal is None

    recovered = import_service.persist_exhausted_recovery(
        job_id=queued_job.id,
        now=NOW + timedelta(seconds=1),
        error=ImportPostclaimDatabaseUnavailable(
            expected_fence=worker_job.fence,
            observed_lease_until=worker_job.lease_until,
        ),
    )

    assert recovered.status is ImportJobStatus.FAILED_RETRYABLE
    assert recovered.next_retry_at == NOW + timedelta(seconds=6)
    with client.app.state.container.session_factory() as session:
        stored = session.get(ImportJob, queued_job.id)
        assert stored is not None
        assert stored.row_version > worker_job.fence
        assert stored.processing_lease_until is None
        assert session.scalar(
            select(func.count())
            .select_from(ImportDispatchOutbox)
            .where(ImportDispatchOutbox.import_job_id == queued_job.id)
        ) == 2


def test_delayed_postclaim_exhaustion_preserves_new_owner_and_reuses_future_dispatch(
    client: TestClient, import_service: ImportService, queued_job: ImportJob
) -> None:
    stale, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert stale is not None and terminal is None
    current, terminal = import_service._start_worker_job(
        job_id=queued_job.id, now=NOW + timedelta(seconds=361)
    )
    assert current is not None and terminal is None
    with client.app.state.container.session_factory() as session:
        before = session.get(ImportJob, queued_job.id)
        assert before is not None
        before_status = before.status

    error = ImportPostclaimDatabaseUnavailable(
        expected_fence=stale.fence,
        observed_lease_until=stale.lease_until,
    )
    first = import_service.persist_exhausted_recovery(
        job_id=queued_job.id, now=NOW + timedelta(seconds=362), error=error
    )
    import_service._renew_lease(worker_job=current, now=NOW + timedelta(seconds=400))
    with client.app.state.container.session_factory() as session:
        renewed = session.get(ImportJob, queued_job.id)
        assert renewed is not None
        renewed_heartbeat = renewed.heartbeat_at
        renewed_lease = renewed.processing_lease_until
        renewed_fence = renewed.row_version
        renewed_attempt_count = renewed.attempt_count
    second = import_service.persist_exhausted_recovery(
        job_id=queued_job.id, now=NOW + timedelta(seconds=401), error=error
    )

    assert first.status is second.status is ImportJobStatus.VALIDATING
    with client.app.state.container.session_factory() as session:
        stored = session.get(ImportJob, queued_job.id)
        assert stored is not None
        assert stored.status is before_status
        assert stored.heartbeat_at == renewed_heartbeat
        assert stored.processing_lease_until == renewed_lease
        assert stored.row_version == renewed_fence
        assert stored.attempt_count == renewed_attempt_count
        dispatches = list(
            session.scalars(
                select(ImportDispatchOutbox)
                .where(ImportDispatchOutbox.import_job_id == queued_job.id)
                .order_by(ImportDispatchOutbox.dispatch_generation)
            )
        )
        assert len(dispatches) == 2
        recovery = dispatches[-1]
        assert recovery.status is OutboxStatus.PENDING
        assert recovery.dispatch_generation == 2
        assert recovery.task_id == f"import:{queued_job.id}:{queued_job.manifest_semantic_digest}:2"
        assert recovery.next_attempt_at == renewed_lease
        assert recovery.attempt_count == 0
        assert recovery.created_at.replace(tzinfo=UTC) == NOW + timedelta(seconds=362)


def test_task_retry_budgets_are_independent_and_never_return_success() -> None:
    task = _FakeTask(retries=2, headers={"x-import-preclaim-retries": "2"})
    with pytest.raises(_RetryRequested) as lease_retry:
        _retry_lease_recovery(
            task,
            ImportLeaseLost(expected_fence=1, observed_lease_until=None),
            organization_id=INTERNAL_ORGANIZATION_ID,
            import_job_id=uuid4(),
            countdown=1,
        )
    assert lease_retry.value.max_retries == 5

    preclaim = _FakeTask(retries=7, headers={})
    with pytest.raises(_RetryRequested) as requested:
        _retry_preclaim(preclaim, ImportPreclaimDatabaseUnavailable())
    assert requested.value.max_retries == 5
    assert requested.value.headers == {"x-import-preclaim-retries": "1"}

    second_preclaim = _FakeTask(retries=8, headers={"x-import-preclaim-retries": "1"})
    with pytest.raises(_RetryRequested) as second:
        _retry_preclaim(second_preclaim, ImportPreclaimDatabaseUnavailable())
    assert second.value.headers == {"x-import-preclaim-retries": "2"}
    with pytest.raises(ImportPreclaimDatabaseUnavailable):
        _retry_preclaim(
            _FakeTask(retries=9, headers={"x-import-preclaim-retries": "2"}),
            ImportPreclaimDatabaseUnavailable(),
        )


def test_task_preclaim_retries_twice_with_job_id_only_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = uuid4()
    service = _TaskLayerService(ImportPreclaimDatabaseUnavailable())
    monkeypatch.setattr(import_tasks, "_build_import_service", lambda _org: service)

    with pytest.raises(_RetryRequested) as first:
        _run_task_layer(monkeypatch, job_id=job_id, retries=0, headers={})
    assert first.value.countdown == 5
    assert first.value.max_retries == 5
    assert first.value.headers == {"x-import-preclaim-retries": "1"}

    with pytest.raises(_RetryRequested) as second:
        _run_task_layer(
            monkeypatch,
            job_id=job_id,
            retries=1,
            headers={"x-import-preclaim-retries": "1"},
        )
    assert second.value.headers == {"x-import-preclaim-retries": "2"}

    with pytest.raises(ImportPreclaimDatabaseUnavailable):
        _run_task_layer(
            monkeypatch,
            job_id=job_id,
            retries=2,
            headers={"x-import-preclaim-retries": "2"},
        )
    assert service.job_ids == [job_id, job_id, job_id]


def test_worker_process_reuses_one_container_and_closes_it_on_shutdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = _CloseTrackingContainer()
    builds: list[Settings] = []

    def build(settings: Settings) -> object:
        builds.append(settings)
        return container

    monkeypatch.setattr(import_tasks, "_worker_container", None)
    monkeypatch.setattr(import_tasks, "build_container", build)

    first = import_tasks._get_worker_container()
    second = import_tasks._get_worker_container()
    import_tasks._shutdown_worker_process()

    assert first is second is container
    assert len(builds) == 1
    assert container.close_count == 1
    assert import_tasks._worker_container is None


def test_worker_shutdown_drops_closed_container_even_when_close_reports_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = _CloseTrackingContainer(error=RuntimeError("close failed"))
    monkeypatch.setattr(import_tasks, "_worker_container", container)

    with pytest.raises(RuntimeError, match="close failed"):
        import_tasks._shutdown_worker_process()

    assert container.close_count == 1
    assert import_tasks._worker_container is None


def test_app_container_closes_redis_s3_and_engine_without_network_calls() -> None:
    redis_client = _CloseTrackingResource()
    s3_client = _CloseTrackingResource()
    engine = _DisposeTrackingResource()
    container = AppContainer(
        settings=Settings(_env_file=None),
        session_factory=cast(object, object()),
        redis_client=cast(Redis, redis_client),
        object_storage=cast(ObjectStorage, object()),
        engine=cast(Engine, engine),
        s3_client=s3_client,
    )

    container.close()

    assert redis_client.close_count == 1
    assert s3_client.close_count == 1
    assert engine.dispose_count == 1


def test_app_container_still_closes_s3_and_engine_when_redis_close_fails() -> None:
    redis_client = _CloseTrackingResource(error=RuntimeError("redis close failed"))
    s3_client = _CloseTrackingResource()
    engine = _DisposeTrackingResource()
    container = AppContainer(
        settings=Settings(_env_file=None),
        session_factory=cast(object, object()),
        redis_client=cast(Redis, redis_client),
        object_storage=cast(ObjectStorage, object()),
        engine=cast(Engine, engine),
        s3_client=s3_client,
    )

    with pytest.raises(RuntimeError, match="redis close failed"):
        container.close()

    assert redis_client.close_count == 1
    assert s3_client.close_count == 1
    assert engine.dispose_count == 1


@pytest.mark.parametrize(
    ("error", "countdown"),
    [
        (ImportLeaseLost(expected_fence=1, observed_lease_until=None), 1),
        (
            ImportPostclaimDatabaseUnavailable(
                expected_fence=1,
                observed_lease_until=NOW + timedelta(seconds=360),
            ),
            1,
        ),
    ],
)
def test_task_lease_and_postclaim_recovery_have_separate_finite_budget(
    monkeypatch: pytest.MonkeyPatch,
    error: ImportLeaseLost | ImportPostclaimDatabaseUnavailable,
    countdown: int,
) -> None:
    job_id = uuid4()
    service = _TaskLayerService(error)
    monkeypatch.setattr(import_tasks, "_build_import_service", lambda _org: service)

    with pytest.raises(_RetryRequested) as retry:
        _run_task_layer(
            monkeypatch,
            job_id=job_id,
            retries=2,
            headers={"x-import-preclaim-retries": "2"},
        )

    assert retry.value.countdown == countdown
    assert retry.value.max_retries == 5
    assert retry.value.headers == {
        "x-import-preclaim-retries": "2",
        "x-import-lease-recovery-retries": "1",
    }


def test_task_lease_held_uses_the_observed_lease_expiry_for_countdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = uuid4()
    service = _TaskLayerService(
        ImportLeaseHeld(
            expected_fence=4,
            observed_lease_until=NOW + timedelta(seconds=17),
        )
    )
    monkeypatch.setattr(import_tasks, "_build_import_service", lambda _org: service)
    monkeypatch.setattr(import_tasks, "datetime", _FixedTaskDatetime)

    with pytest.raises(_RetryRequested) as retry:
        _run_task_layer(monkeypatch, job_id=job_id, retries=0, headers={})

    assert retry.value.countdown == 17
    assert retry.value.headers == {"x-import-lease-recovery-retries": "1"}


def test_task_recovery_exhaustion_persists_then_raises_not_ack(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = uuid4()
    service = _TaskLayerService(
        ImportPostclaimDatabaseUnavailable(
            expected_fence=1,
            observed_lease_until=NOW + timedelta(seconds=360),
        )
    )
    persisted: list[tuple[UUID, bool]] = []

    def persist(
        *,
        organization_id: UUID,
        import_job_id: UUID,
        error: ImportPostclaimDatabaseUnavailable | ImportLeaseHeld | ImportLeaseLost,
    ) -> None:
        assert organization_id == INTERNAL_ORGANIZATION_ID
        persisted.append((import_job_id, isinstance(error, ImportPostclaimDatabaseUnavailable)))

    monkeypatch.setattr(import_tasks, "_build_import_service", lambda _org: service)
    monkeypatch.setattr(import_tasks, "_persist_exhausted_recovery", persist)

    with pytest.raises(ImportRecoveryExhausted):
        _run_task_layer(
            monkeypatch,
            job_id=job_id,
            retries=5,
            headers={"x-import-lease-recovery-retries": "3"},
        )

    assert persisted == [(job_id, True)]
    assert service.job_ids == [job_id]


def test_task_exhaustion_with_new_owner_preserves_lease_and_adds_one_future_dispatch(
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stale, terminal = import_service._start_worker_job(job_id=queued_job.id, now=NOW)
    assert stale is not None and terminal is None
    current, terminal = import_service._start_worker_job(
        job_id=queued_job.id, now=NOW + timedelta(seconds=361)
    )
    assert current is not None and terminal is None

    error = ImportPostclaimDatabaseUnavailable(
        expected_fence=stale.fence,
        observed_lease_until=stale.lease_until,
    )
    task_service = _PersistentTaskLayerService(import_service, error)
    monkeypatch.setattr(import_tasks, "_build_import_service", lambda _org: task_service)
    monkeypatch.setattr(_FixedTaskDatetime, "value", NOW + timedelta(seconds=362))
    monkeypatch.setattr(import_tasks, "datetime", _FixedTaskDatetime)

    with pytest.raises(ImportRecoveryExhausted):
        _run_task_layer(
            monkeypatch,
            job_id=queued_job.id,
            retries=5,
            headers={"x-import-lease-recovery-retries": "3"},
        )

    import_service._renew_lease(worker_job=current, now=NOW + timedelta(seconds=400))
    with client.app.state.container.session_factory() as session:
        renewed = session.get(ImportJob, queued_job.id)
        assert renewed is not None
        renewed_heartbeat = renewed.heartbeat_at
        renewed_lease = renewed.processing_lease_until
        renewed_fence = renewed.row_version
        renewed_attempt_count = renewed.attempt_count
        renewed_status = renewed.status

    monkeypatch.setattr(_FixedTaskDatetime, "value", NOW + timedelta(seconds=401))
    with pytest.raises(ImportRecoveryExhausted):
        _run_task_layer(
            monkeypatch,
            job_id=queued_job.id,
            retries=5,
            headers={"x-import-lease-recovery-retries": "3"},
        )

    with client.app.state.container.session_factory() as session:
        stored = session.get(ImportJob, queued_job.id)
        assert stored is not None
        assert stored.status is renewed_status
        assert stored.heartbeat_at == renewed_heartbeat
        assert stored.processing_lease_until == renewed_lease
        assert stored.row_version == renewed_fence
        assert stored.attempt_count == renewed_attempt_count
        dispatches = list(
            session.scalars(
                select(ImportDispatchOutbox)
                .where(ImportDispatchOutbox.import_job_id == queued_job.id)
                .order_by(ImportDispatchOutbox.dispatch_generation)
            )
        )
        assert len(dispatches) == 2
        assert dispatches[1].dispatch_generation == 2
        assert dispatches[1].task_id == (
            f"import:{queued_job.id}:{queued_job.manifest_semantic_digest}:2"
        )
        assert dispatches[1].next_attempt_at == renewed_lease
        assert dispatches[1].attempt_count == 0
        assert dispatches[1].created_at.replace(tzinfo=UTC) == NOW + timedelta(seconds=362)


def test_out_of_order_retry_message_waits_then_terminal_duplicate_is_safe(
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = import_service.catalog_service.persist_or_reuse_snapshot

    def fail_once(**_kwargs: object) -> object:
        raise RedisConnectionError("broker unavailable")

    monkeypatch.setattr(import_service.catalog_service, "persist_or_reuse_snapshot", fail_once)
    assert import_service.run_job(job_id=queued_job.id, now=NOW).status is ImportJobStatus.FAILED_RETRYABLE
    monkeypatch.setattr(import_service.catalog_service, "persist_or_reuse_snapshot", original)

    early = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=1))
    succeeded = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=5))
    duplicate = import_service.run_job(job_id=queued_job.id, now=NOW + timedelta(seconds=6))

    assert early.status is ImportJobStatus.FAILED_RETRYABLE
    assert succeeded.status is duplicate.status is ImportJobStatus.SUCCEEDED
    assert succeeded.snapshot_id is not None
    with client.app.state.container.session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(CaptureSnapshot).where(
                CaptureSnapshot.id == succeeded.snapshot_id
            )
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(SnapshotSku).where(
                SnapshotSku.snapshot_id == succeeded.snapshot_id
            )
        ) == 1


def test_worker_reuses_existing_snapshot_for_a_second_confirmed_batch(
    client: TestClient,
    import_service: ImportService,
    queued_job: ImportJob,
    auth_headers: dict[str, str],
    valid_request: dict[str, object],
) -> None:
    assert import_service.run_job(job_id=queued_job.id, now=NOW).status is ImportJobStatus.SUCCEEDED
    batch_id = _clone_confirmed_batch(client=client, queued_job=queued_job)
    request = request_with_seeded_batch(client, valid_request)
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


def live_seed_broker_recovery_job(state_file: str) -> None:
    """Seed a committed outbox row for the isolated container fault-injection gate."""
    container = build_container(Settings())
    try:
        service, job_id, object_key = _live_confirmed_import(container, key_prefix="broker")
        try:
            _update_live_state(
                state_file,
                broker_job_id=str(job_id),
                broker_object_key=object_key,
            )
        finally:
            service._session.close()
    finally:
        container.close()
    print("LIVE_BROKER_JOB_SEEDED")


def live_dispatch_while_broker_is_down(state_file: str) -> None:
    """Run the real dispatcher while Redis is stopped and assert durable release."""
    state = _read_live_state(state_file)
    job_id = UUID(state["broker_job_id"])
    container = build_container(Settings())
    now = datetime.now(UTC)
    try:
        _celery_app, run_task, _dispatch_task = _live_project_celery_tasks()
        import_tasks._dispatch_import_outbox(
            session_factory=container.session_factory,
            sender=run_task,
            settings=container.settings,
            now=now,
            clock=lambda: datetime.now(UTC),
        )
        with container.session_factory() as session:
            dispatch = session.scalar(
                select(ImportDispatchOutbox).where(
                    ImportDispatchOutbox.import_job_id == job_id
                )
            )
            assert dispatch is not None
            assert dispatch.status is OutboxStatus.PENDING
            assert dispatch.claim_token is None
            assert dispatch.lease_until is None
    finally:
        container.close()
    print("LIVE_BROKER_FAILURE_DURABLE")


def live_wait_for_broker_recovery(state_file: str, timeout_seconds: int = 120) -> None:
    """Wait with a finite deadline for Beat and Worker to complete the seeded job."""
    state = _read_live_state(state_file)
    job_id = UUID(state["broker_job_id"])
    container = build_container(Settings())
    try:
        _wait_for_live_job_success(
            container=container,
            job_id=job_id,
            expected_object_key=state["broker_object_key"],
            timeout_seconds=timeout_seconds,
        )
    finally:
        container.close()
    print("LIVE_BROKER_RECOVERY_SUCCEEDED")


def live_seed_post_catalog_crash(state_file: str) -> None:
    """Persist T05 output but intentionally omit imports terminal transaction C."""
    container = build_container(Settings())
    try:
        service, job_id, object_key = _live_confirmed_import(container, key_prefix="crash")
        try:
            short_lease_service = ImportService(
                session=service._session,
                repository=service._repository,
                upload_batch_repository=service._upload_batches,
                audit_service=service._audit,
                session_factory=container.session_factory,
                catalog_service=CatalogSnapshotService(container.session_factory),
                processing_lease_seconds=5,
            )
            worker_job, terminal = short_lease_service._start_worker_job(
                job_id=job_id, now=datetime.now(UTC)
            )
            assert worker_job is not None and terminal is None
            manifest = short_lease_service._validated_worker_manifest(worker_job)
            short_lease_service._mark_splitting(worker_job=worker_job, now=datetime.now(UTC))
            persisted = short_lease_service._run_catalog(
                worker_job=worker_job,
                manifest=manifest,
                now=datetime.now(UTC),
            )
            _update_live_state(
                state_file,
                crash_job_id=str(job_id),
                crash_snapshot_id=str(persisted.snapshot_id),
                crash_object_key=object_key,
            )
        finally:
            service._session.close()
    finally:
        container.close()
    print("LIVE_POST_CATALOG_CRASH_INJECTED")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(91)


def live_send_duplicate_crash_messages(state_file: str) -> None:
    """Send the same deterministic task id twice after the short lease expires."""
    state = _read_live_state(state_file)
    job_id = UUID(state["crash_job_id"])
    container = build_container(Settings())
    try:
        _celery_app, run_task, _dispatch_task = _live_project_celery_tasks()
        with container.session_factory() as session:
            dispatch = session.scalar(
                select(ImportDispatchOutbox).where(
                    ImportDispatchOutbox.import_job_id == job_id,
                    ImportDispatchOutbox.dispatch_generation == 1,
                )
            )
            assert dispatch is not None
            task_id = dispatch.task_id
        for _ in range(2):
            run_task.apply_async(
                args=(str(job_id),),
                task_id=task_id,
            )
    finally:
        container.close()
    print("LIVE_DUPLICATE_TASKS_SENT")


def live_wait_for_crash_recovery(state_file: str, timeout_seconds: int = 120) -> None:
    """Assert crash recovery reuses one snapshot and does not duplicate its SKU."""
    state = _read_live_state(state_file)
    job_id = UUID(state["crash_job_id"])
    expected_snapshot_id = UUID(state["crash_snapshot_id"])
    container = build_container(Settings())
    try:
        snapshot_id = _wait_for_live_job_success(
            container=container,
            job_id=job_id,
            expected_object_key=state["crash_object_key"],
            timeout_seconds=timeout_seconds,
        )
        assert snapshot_id == expected_snapshot_id
        with container.session_factory() as session:
            assert session.scalar(
                select(func.count()).select_from(CaptureSnapshot).where(
                    CaptureSnapshot.id == snapshot_id
                )
            ) == 1
            assert session.scalar(
                select(func.count()).select_from(SnapshotSku).where(
                    SnapshotSku.snapshot_id == snapshot_id
                )
            ) == 1
    finally:
        container.close()
    print("LIVE_CRASH_RECOVERY_SUCCEEDED")


def _live_confirmed_import(
    container: AppContainer, *, key_prefix: str
) -> tuple[ImportService, UUID, str]:
    account_id, batch_id, snapshot_id = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    payload = f"wp08-{key_prefix}-{snapshot_id}".encode()
    sha256_hex = hashlib.sha256(payload).hexdigest()
    checksum = base64.b64encode(hashlib.sha256(payload).digest()).decode("ascii")
    object_key = original_object_key(
        organization_id=INTERNAL_ORGANIZATION_ID,
        supplier_product_id="123456",
        snapshot_id=snapshot_id,
        sha256=sha256_hex,
        content_type="image/jpeg",
    )
    _live_upload_and_verify_object(
        container=container,
        object_key=object_key,
        payload=payload,
        expected_checksum=checksum,
    )
    manifest = {
        "schema_version": "1.1",
        "source": {
            "platform": "1688",
            "product_url": "https://detail.1688.com/offer/123456.html",
            "supplier_product_id": "123456",
            "captured_at": now.isoformat().replace("+00:00", "Z"),
        },
        "product": {"title_zh": f"容器恢复验证-{key_prefix}"},
        "skus": [
            {
                "supplier_sku_id": f"sku-{key_prefix}",
                "supplier_sku_name_zh": "验证款",
                "attributes": [{"name_zh": "颜色", "value_zh": "红色"}],
                "asset_client_ids": ["img-1"],
            }
        ],
        "assets": [
            {
                "client_id": "img-1",
                "kind": "product_image",
                "filename": "product.jpg",
                "sha256": sha256_hex,
                "content_type": "image/jpeg",
                "byte_size": len(payload),
            }
        ],
    }
    with container.session_factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"live-{key_prefix}-{account_id}@example.test",
                password_hash="test-only-password-hash",
            )
        )
        session.flush()
        session.add(
            UploadBatch(
                id=batch_id,
                snapshot_id=snapshot_id,
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="123456",
                idempotency_key=f"batch-{key_prefix}-{uuid4()}",
                request_digest="b" * 64,
                status=UploadBatchStatus.CONFIRMED,
                item_count=1,
                total_byte_size=len(payload),
                cleanup_after=now + timedelta(days=1),
                confirmed_at=now,
            )
        )
        session.flush()
        session.add(
            UploadItem(
                id=uuid4(),
                batch_id=batch_id,
                client_id="img-1",
                object_key=object_key,
                original_filename="product.jpg",
                content_type="image/jpeg",
                byte_size=len(payload),
                sha256_hex=sha256_hex,
                checksum_sha256_base64=checksum,
                status=UploadItemStatus.CONFIRMED,
                confirmed_at=now,
            )
        )

    session = container.session_factory()
    service = ImportService(
        session=session,
        repository=ImportRepository(session),
        upload_batch_repository=UploadBatchRepository(session),
        audit_service=AuditService(),
        session_factory=container.session_factory,
        catalog_service=CatalogSnapshotService(container.session_factory),
    )
    with session.begin():
        view, _created = service.create(
            account_id=account_id,
            actor_id=account_id,
            idempotency_key=f"import-{key_prefix}-{uuid4()}",
            request_id=f"create-{uuid4()}",
            upload_batch_id=batch_id,
            manifest=manifest,
        )
    with session.begin():
        service.confirm(
            account_id=account_id,
            actor_id=account_id,
            job_id=view.id,
            confirmation_key=f"confirm-{uuid4()}",
            request_id=f"confirm-{uuid4()}",
        )
    return service, view.id, object_key


def _wait_for_live_job_success(
    *,
    container: AppContainer,
    job_id: UUID,
    expected_object_key: str,
    timeout_seconds: int,
) -> UUID:
    deadline = time.monotonic() + timeout_seconds
    last_status = "missing"
    while time.monotonic() < deadline:
        with container.session_factory() as session:
            job = session.get(ImportJob, job_id)
            if job is not None:
                last_status = job.status.value
                if job.status is ImportJobStatus.SUCCEEDED:
                    assert job.snapshot_id is not None
                    assert session.scalar(
                        select(func.count()).select_from(Asset).where(
                            Asset.snapshot_id == job.snapshot_id,
                            Asset.object_key == expected_object_key,
                        )
                    ) == 1
                    assert session.scalar(
                        select(func.count()).select_from(SnapshotSku).where(
                            SnapshotSku.snapshot_id == job.snapshot_id
                        )
                    ) == 1
                    return job.snapshot_id
                if job.status is ImportJobStatus.FAILED_BLOCKED:
                    raise AssertionError(f"live import was blocked: {job.last_error_code}")
        time.sleep(1)
    raise AssertionError(f"live import timed out with status {last_status}")


def _live_upload_and_verify_object(
    *,
    container: AppContainer,
    object_key: str,
    payload: bytes,
    expected_checksum: str,
) -> None:
    client = container.s3_client
    if client is None:
        raise AssertionError("live MinIO client is unavailable")
    create_bucket = getattr(client, "create_bucket")
    put_object = getattr(client, "put_object")
    try:
        create_bucket(Bucket=container.settings.s3_bucket)
    except ClientError as error:
        code = str(error.response.get("Error", {}).get("Code", ""))
        if code not in {"BucketAlreadyExists", "BucketAlreadyOwnedByYou"}:
            raise
    put_object(
        Bucket=container.settings.s3_bucket,
        Key=object_key,
        Body=payload,
        ContentType="image/jpeg",
        ChecksumSHA256=expected_checksum,
        IfNoneMatch="*",
    )
    stored = container.object_storage.head(object_key=object_key)
    assert stored.byte_size == len(payload)
    assert stored.content_type == "image/jpeg"
    assert stored.checksum_sha256_base64 == expected_checksum


def _live_project_celery_tasks() -> tuple[object, object, object]:
    from app.celery_app import celery_app

    broker_url = str(celery_app.conf.broker_url)
    if not broker_url.startswith("redis://"):
        raise AssertionError("live Celery broker must use the configured Redis transport")
    run_task = celery_app.tasks["imports.run_job"]
    dispatch_task = celery_app.tasks["imports.dispatch_outbox"]
    if run_task.app is not celery_app or dispatch_task.app is not celery_app:
        raise AssertionError("live import tasks are not bound to the project Celery app")
    return celery_app, run_task, dispatch_task


def _read_live_state(state_file: str) -> dict[str, str]:
    raw = json.loads(Path(state_file).read_text(encoding="utf-8"))
    assert isinstance(raw, dict)
    return {str(key): str(value) for key, value in raw.items()}


def _update_live_state(state_file: str, **values: str) -> None:
    path = Path(state_file)
    state = _read_live_state(state_file) if path.exists() else {}
    state.update(values)
    path.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")


class _TransientDatabaseError(Exception):
    sqlstate = "40P01"


class _DatabaseError(Exception):
    def __init__(self, sqlstate: str | None) -> None:
        self.sqlstate = sqlstate


class _RetryRequested(Exception):
    def __init__(self, *, countdown: int, max_retries: int, headers: dict[str, str]) -> None:
        self.countdown = countdown
        self.max_retries = max_retries
        self.headers = headers


class _FakeTask:
    def __init__(self, *, retries: int, headers: dict[str, str]) -> None:
        self.request = _FakeRequest(retries=retries, headers=headers)

    def retry(
        self, *, exc: Exception, countdown: int, max_retries: int, headers: dict[str, str]
    ) -> _RetryRequested:
        del exc
        return _RetryRequested(countdown=countdown, max_retries=max_retries, headers=headers)


class _FakeRequest:
    def __init__(self, *, retries: int, headers: dict[str, str]) -> None:
        self.retries = retries
        self.headers = headers


class _TaskLayerService:
    def __init__(self, error: Exception) -> None:
        self._error = error
        self.job_ids: list[UUID] = []

    def run_job(self, *, job_id: UUID, now: datetime) -> None:
        del now
        self.job_ids.append(job_id)
        raise self._error


class _PersistentTaskLayerService:
    def __init__(
        self,
        delegate: ImportService,
        error: ImportPostclaimDatabaseUnavailable | ImportLeaseHeld | ImportLeaseLost,
    ) -> None:
        self._delegate = delegate
        self._error = error

    def run_job(self, *, job_id: UUID, now: datetime) -> None:
        del job_id, now
        raise self._error

    def persist_exhausted_recovery(
        self,
        *,
        job_id: UUID,
        now: datetime,
        error: ImportPostclaimDatabaseUnavailable | ImportLeaseHeld | ImportLeaseLost,
    ) -> object:
        return self._delegate.persist_exhausted_recovery(job_id=job_id, now=now, error=error)


class _FixedTaskDatetime:
    value = NOW

    @staticmethod
    def now(_timezone: object) -> datetime:
        return _FixedTaskDatetime.value


class _CloseTrackingContainer:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.close_count = 0
        self.error = error

    def close(self) -> None:
        self.close_count += 1
        if self.error is not None:
            raise self.error


class _CloseTrackingResource:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.close_count = 0
        self.error = error

    def close(self) -> None:
        self.close_count += 1
        if self.error is not None:
            raise self.error


class _DisposeTrackingResource:
    def __init__(self) -> None:
        self.dispose_count = 0

    def dispose(self) -> None:
        self.dispose_count += 1


def _run_task_layer(
    monkeypatch: pytest.MonkeyPatch,
    *,
    job_id: UUID,
    retries: int,
    headers: dict[str, str],
) -> None:
    def retry(
        *, exc: Exception, countdown: int, max_retries: int, headers: dict[str, str]
    ) -> _RetryRequested:
        del exc
        raise _RetryRequested(
            countdown=countdown,
            max_retries=max_retries,
            headers=headers,
        )

    monkeypatch.setattr(import_tasks.run_import_job, "retry", retry)
    import_tasks.run_import_job.push_request(headers=headers, retries=retries)
    try:
        import_tasks.run_import_job.run(str(job_id))
    finally:
        import_tasks.run_import_job.pop_request()
