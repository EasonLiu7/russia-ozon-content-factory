from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select

from app.core.security import AuthenticatedPrincipal
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import AuditService
from app.modules.catalog.models import CaptureSnapshot, SnapshotStatus, SourceProduct
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob, ImportJobTransition
from app.modules.storage.models import UploadBatch, UploadBatchStatus, UploadItem
from tests.imports.test_create_import import _request_with_seeded_batch


pytest_plugins = (
    "tests.accounts.conftest",
    "tests.imports.test_create_import",
)


def _create_ready_import(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> UUID:
    created = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "import-to-confirm"},
        json=_request_with_seeded_batch(client, valid_request),
    )
    assert created.status_code == 201
    return UUID(created.json()["id"])


def _dispatch_count(client: TestClient, job_id: UUID) -> int:
    with client.app.state.container.session_factory() as session:
        return int(
            session.scalar(
                select(func.count(ImportDispatchOutbox.id)).where(
                    ImportDispatchOutbox.import_job_id == job_id
                )
            )
            or 0
        )


def test_confirm_returns_202_and_creates_one_dispatch(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    job_id = _create_ready_import(client, auth_headers, valid_request)

    response = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers={**auth_headers, "Idempotency-Key": "confirm-001"},
    )

    assert response.status_code == 202
    assert response.json()["status"] == "QUEUED"
    assert _dispatch_count(client, job_id) == 1
    with client.app.state.container.session_factory() as session:
        dispatch = session.scalar(
            select(ImportDispatchOutbox).where(ImportDispatchOutbox.import_job_id == job_id)
        )
        assert dispatch is not None
        job = session.get(ImportJob, job_id)
        assert job is not None
        assert dispatch.dispatch_generation == 1
        assert dispatch.task_id == f"import:{job_id}:{job.manifest_semantic_digest}:1"
        transitions = list(
            session.scalars(
                select(ImportJobTransition)
                .where(ImportJobTransition.import_job_id == job_id)
                .order_by(ImportJobTransition.created_at, ImportJobTransition.id)
            )
        )
        assert transitions[-1].from_status == ImportJobStatus.READY_TO_CONFIRM
        assert transitions[-1].to_status == ImportJobStatus.QUEUED
        assert transitions[-1].reason_code == "IMPORT_CONFIRMED"
        assert transitions[-1].request_id == "import-create-trace"
        events = list(
            session.scalars(select(AuditEvent).where(AuditEvent.entity_id == str(job_id)))
        )
        confirmed = [event for event in events if event.action == "imports.job.confirmed"]
        assert len(confirmed) == 1
        assert confirmed[0].context == {
            "import_job_id": str(job_id),
            "status": "QUEUED",
            "dispatch_generation": 1,
        }


def test_repeated_confirm_does_not_add_second_generation(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    job_id = _create_ready_import(client, auth_headers, valid_request)
    url = f"/api/v1/imports/{job_id}/confirm"
    headers = {**auth_headers, "Idempotency-Key": "confirm-001"}

    assert client.post(url, headers=headers).status_code == 202
    assert client.post(url, headers=headers).status_code == 202
    assert _dispatch_count(client, job_id) == 1


def test_confirm_rejects_unconfirmed_upload_batch_without_writing_dispatch(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    job_id = _create_ready_import(client, auth_headers, valid_request)
    with client.app.state.container.session_factory.begin() as session:
        job = session.get(ImportJob, job_id)
        assert job is not None
        batch = session.get(UploadBatch, job.upload_batch_id)
        assert batch is not None
        batch.status = UploadBatchStatus.OPEN

    response = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers={**auth_headers, "Idempotency-Key": "confirm-002"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "UPLOAD_BATCH_INCOMPLETE"
    assert _dispatch_count(client, job_id) == 0


def test_confirm_rejects_product_scope_mismatch_without_writing_dispatch(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    job_id = _create_ready_import(client, auth_headers, valid_request)
    with client.app.state.container.session_factory.begin() as session:
        job = session.get(ImportJob, job_id)
        assert job is not None
        batch = session.get(UploadBatch, job.upload_batch_id)
        assert batch is not None
        batch.supplier_product_id = "different-product"

    response = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers={**auth_headers, "Idempotency-Key": "confirm-product-scope"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "IMPORT_ACCOUNT_SCOPE_MISMATCH"
    assert _dispatch_count(client, job_id) == 0


def test_confirm_rejects_material_mismatch_without_writing_dispatch(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    job_id = _create_ready_import(client, auth_headers, valid_request)
    with client.app.state.container.session_factory.begin() as session:
        job = session.get(ImportJob, job_id)
        assert job is not None
        item = session.scalar(select(UploadItem).where(UploadItem.batch_id == job.upload_batch_id))
        assert item is not None
        item.sha256_hex = "b" * 64

    response = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers={**auth_headers, "Idempotency-Key": "confirm-material-mismatch"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "IMPORT_ASSET_MISMATCH"
    assert _dispatch_count(client, job_id) == 0


def test_confirm_rejects_terminal_job_without_writing_dispatch(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    job_id = _create_ready_import(client, auth_headers, valid_request)
    with client.app.state.container.session_factory.begin() as session:
        job = session.get(ImportJob, job_id)
        assert job is not None
        job.status = ImportJobStatus.FAILED_BLOCKED
        job.last_error_code = "IMPORT_CONTRACT_INVALID"
        job.completed_at = datetime.now(UTC)

    response = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers={**auth_headers, "Idempotency-Key": "confirm-003"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "IMPORT_NOT_CONFIRMABLE"
    assert _dispatch_count(client, job_id) == 0


def test_confirm_is_atomic_when_audit_write_fails(
    client: TestClient,
    auth_headers: dict[str, str],
    valid_request: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = _create_ready_import(client, auth_headers, valid_request)

    def fail_audit(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(AuditService, "append", fail_audit)
    try:
        client.post(
            f"/api/v1/imports/{job_id}/confirm",
            headers={**auth_headers, "Idempotency-Key": "confirm-atomic"},
        )
    except RuntimeError as error:
        assert str(error) == "synthetic audit failure"
    else:
        raise AssertionError("confirmation must fail when its audit event cannot be written")

    with client.app.state.container.session_factory() as session:
        job = session.get(ImportJob, job_id)
        assert job is not None
        assert job.status is ImportJobStatus.READY_TO_CONFIRM
    assert _dispatch_count(client, job_id) == 0


def test_cross_account_confirm_is_indistinguishable_from_missing_job(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    job_id = _create_ready_import(client, auth_headers, valid_request)
    original_principal = client.app.state.test_principal
    client.app.state.test_principal = AuthenticatedPrincipal(
        account_id=UUID("00000000-0000-0000-0000-000000000099"),
        email_normalized="other@example.test",
        roles=frozenset({"operator"}),
        capabilities=frozenset({"import:confirm"}),
    )
    try:
        cross_account = client.post(
            f"/api/v1/imports/{job_id}/confirm",
            headers={**auth_headers, "Idempotency-Key": "confirm-other"},
        )
        missing = client.post(
            "/api/v1/imports/00000000-0000-0000-0000-000000000098/confirm",
            headers={**auth_headers, "Idempotency-Key": "confirm-missing"},
        )
    finally:
        client.app.state.test_principal = original_principal

    assert cross_account.status_code == missing.status_code == 404
    assert cross_account.json() == missing.json()
    assert _dispatch_count(client, job_id) == 0


def test_confirm_requires_import_confirm_capability(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    job_id = _create_ready_import(client, auth_headers, valid_request)
    original_principal = client.app.state.test_principal
    client.app.state.test_principal = AuthenticatedPrincipal(
        account_id=original_principal.account_id,
        email_normalized=original_principal.email_normalized,
        roles=original_principal.roles,
        capabilities=frozenset({"import:create"}),
    )
    try:
        response = client.post(
            f"/api/v1/imports/{job_id}/confirm",
            headers={**auth_headers, "Idempotency-Key": "confirm-denied"},
        )
    finally:
        client.app.state.test_principal = original_principal

    assert response.status_code == 403
    assert _dispatch_count(client, job_id) == 0


@pytest.mark.parametrize(
    "status",
    [ImportJobStatus.FAILED_RETRYABLE, ImportJobStatus.SUCCEEDED],
)
def test_repeated_confirm_returns_existing_nonblocked_job(
    client: TestClient,
    auth_headers: dict[str, str],
    valid_request: dict[str, object],
    status: ImportJobStatus,
) -> None:
    job_id = _create_ready_import(client, auth_headers, valid_request)
    with client.app.state.container.session_factory.begin() as session:
        job = session.get(ImportJob, job_id)
        assert job is not None
        if status is ImportJobStatus.FAILED_RETRYABLE:
            job.last_error_code = "DATABASE_TEMPORARILY_UNAVAILABLE"
            job.next_retry_at = datetime.now(UTC)
        else:
            batch = session.get(UploadBatch, job.upload_batch_id)
            assert batch is not None
            source_product = SourceProduct(
                id=uuid4(),
                account_id=job.account_id,
                source_platform="1688",
                supplier_product_id="123456",
                canonical_product_url="https://detail.1688.com/offer/123456.html",
            )
            session.add(source_product)
            session.add(
                CaptureSnapshot(
                    id=batch.snapshot_id,
                    account_id=job.account_id,
                    source_product_id=source_product.id,
                    schema_version="1.1",
                    semantic_digest="d" * 64,
                    manifest_json={"schema_version": "1.1"},
                    status=SnapshotStatus.DRAFT,
                    first_captured_at=datetime.now(UTC),
                )
            )
            job.snapshot_id = batch.snapshot_id
            job.snapshot_reused = False
            job.completed_at = datetime.now(UTC)
        job.status = status

    response = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers={**auth_headers, "Idempotency-Key": "confirm-existing"},
    )

    assert response.status_code == 202
    assert response.json()["status"] == status.value
    assert _dispatch_count(client, job_id) == 0
