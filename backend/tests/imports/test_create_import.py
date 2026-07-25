from __future__ import annotations

import sqlite3
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.container import AppContainer
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.modules.accounts.models import Account
from app.modules.accounts.router import get_current_principal
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import AuditService
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportJob, ImportJobTransition
from app.modules.imports.repository import ImportRepository
from app.modules.imports.service import ImportService
from app.modules.storage.models import UploadBatch, UploadBatchStatus, UploadItem, UploadItemStatus
from app.modules.storage.repository import UploadBatchRepository
from tests.accounts.conftest import FakeObjectStorage


pytest_plugins = ("tests.accounts.conftest",)

ORIGIN = "http://127.0.0.1:5173"
SHA256 = "a" * 64


@pytest.fixture()
def owner() -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        account_id=uuid4(),
        email_normalized="owner@example.com",
        roles=frozenset({"operator"}),
        capabilities=frozenset({"import:create", "import:confirm"}),
    )


@pytest.fixture()
def client(
    test_settings,
    session: Session,
    owner: AuthenticatedPrincipal,
    fake_object_storage: FakeObjectStorage,
) -> TestClient:
    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    batch_id = uuid4()
    now = datetime.now(UTC)
    with factory.begin() as database_session:
        database_session.add(
            Account(
                id=owner.account_id,
                email_normalized=owner.email_normalized,
                password_hash="not-a-real-password-hash",
            )
        )
        database_session.add(
            UploadBatch(
                id=batch_id,
                snapshot_id=uuid4(),
                account_id=owner.account_id,
                source_platform="1688",
                supplier_product_id="123456",
                idempotency_key="batch-001",
                request_digest="b" * 64,
                status=UploadBatchStatus.CONFIRMED,
                item_count=1,
                total_byte_size=123,
                cleanup_after=now + timedelta(days=7),
                confirmed_at=now,
            )
        )
        database_session.add(
            UploadItem(
                id=uuid4(),
                batch_id=batch_id,
                client_id="img-1",
                object_key="original/123456/img-1.jpg",
                original_filename="product.jpg",
                content_type="image/jpeg",
                byte_size=123,
                sha256_hex=SHA256,
                checksum_sha256_base64="qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqo=",
                status=UploadItemStatus.CONFIRMED,
            )
        )

    application = create_app(
        settings=test_settings,
        container=AppContainer(
            settings=test_settings,
            session_factory=factory,
            redis_client=cast(object, object()),
            object_storage=fake_object_storage,
        ),
    )
    application.state.test_principal = owner
    application.dependency_overrides[get_current_principal] = (
        lambda: application.state.test_principal
    )
    return TestClient(application)


@pytest.fixture()
def auth_headers() -> dict[str, str]:
    return {"Origin": ORIGIN, "X-Request-ID": "import-create-trace"}


@pytest.fixture()
def valid_request(client: TestClient) -> dict[str, object]:
    del client
    return {
        "upload_batch_id": "00000000-0000-0000-0000-000000000000",
        "manifest": {
            "schema_version": "1.1",
            "source": {
                "platform": "1688",
                "product_url": "https://detail.1688.com/offer/123456.html",
                "supplier_product_id": "123456",
                "captured_at": "2026-07-20T01:00:00Z",
            },
            "product": {"title_zh": "测试商品"},
            "skus": [
                {
                    "supplier_sku_id": "sku-1",
                    "supplier_sku_name_zh": "默认款",
                    "attributes": [{"name_zh": "颜色", "value_zh": "红色"}],
                    "asset_client_ids": ["img-1"],
                }
            ],
            "assets": [
                {
                    "client_id": "img-1",
                    "kind": "product_image",
                    "filename": "product.jpg",
                    "sha256": SHA256,
                    "content_type": "image/jpeg",
                    "byte_size": 123,
                }
            ],
        },
    }


def _request_with_seeded_batch(client: TestClient, valid_request: dict[str, object]) -> dict[str, object]:
    session_factory = client.app.state.container.session_factory
    with session_factory() as session:
        batch_id = session.scalar(
            select(UploadBatch.id).where(
                UploadBatch.account_id == client.app.state.test_principal.account_id
            )
        )
        assert batch_id is not None
    request = deepcopy(valid_request)
    request["upload_batch_id"] = str(batch_id)
    return request


def test_create_then_get_returns_only_public_job_fields(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    request = _request_with_seeded_batch(client, valid_request)
    response = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "import-001"},
        json=request,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "READY_TO_CONFIRM"
    assert body["retry_count"] == 0
    assert body["status_url"] == f"/api/v1/imports/{body['id']}"
    assert "manifest_json" not in body
    assert "request_digest" not in body
    assert "object_key" not in body

    with client.app.state.container.session_factory() as session:
        transitions = list(
            session.scalars(
                select(ImportJobTransition).where(
                    ImportJobTransition.import_job_id == UUID(body["id"])
                )
            )
        )
    assert [
        (item.from_status, item.to_status, item.reason_code, item.attempt_number, item.request_id)
        for item in transitions
    ] == [
        (None, "READY_TO_CONFIRM", "IMPORT_CREATED", 0, "import-create-trace")
    ]
    with client.app.state.container.session_factory() as session:
        event = session.scalar(select(AuditEvent))
    assert event is not None
    assert event.context == {
        "import_job_id": body["id"],
        "status": "READY_TO_CONFIRM",
        "upload_batch_id": request["upload_batch_id"],
    }
    assert not ({"digest", "manifest", "object_key", "cookie", "token", "secret"} & set(event.context))

    fetched = client.get(body["status_url"])
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_same_key_and_digest_returns_same_job(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    request = _request_with_seeded_batch(client, valid_request)
    first = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "import-001"},
        json=request,
    )
    second = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "import-001"},
        json=request,
    )

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]


def test_same_key_with_different_digest_returns_409(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    request = _request_with_seeded_batch(client, valid_request)
    client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "import-001"},
        json=request,
    )
    changed = deepcopy(request)
    manifest = changed["manifest"]
    assert isinstance(manifest, dict)
    product = manifest["product"]
    assert isinstance(product, dict)
    product["title_zh"] = "不同商品标题"

    response = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "import-001"},
        json=changed,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert "不同商品标题" not in response.text


@pytest.mark.parametrize(
    "secret_key",
    ["cookie", "token", "authorization", "password", "secret", "private_key", "browser_profile", "session"],
)
def test_create_rejects_nested_secret_fields_without_echoing_value(
    client: TestClient,
    auth_headers: dict[str, str],
    valid_request: dict[str, object],
    secret_key: str,
) -> None:
    request = _request_with_seeded_batch(client, valid_request)
    manifest = request["manifest"]
    assert isinstance(manifest, dict)
    product = manifest["product"]
    assert isinstance(product, dict)
    product[secret_key] = "must-not-leak"

    response = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": f"secret-{secret_key}"},
        json=request,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "IMPORT_SECRET_FIELD_DETECTED"
    assert "must-not-leak" not in response.text


def test_create_rejects_schema_v1_0_fail_closed(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    request = _request_with_seeded_batch(client, valid_request)
    manifest = request["manifest"]
    assert isinstance(manifest, dict)
    manifest["schema_version"] = "1.0"

    response = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "schema-v1"},
        json=request,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "IMPORT_CONTRACT_INVALID"


@pytest.mark.parametrize(
    "schema_version",
    ["1.0", "9.9", None, 11],
)
def test_create_rejects_unsupported_missing_or_non_string_schema(
    client: TestClient,
    auth_headers: dict[str, str],
    valid_request: dict[str, object],
    schema_version: object,
) -> None:
    request = _request_with_seeded_batch(client, valid_request)
    manifest = request["manifest"]
    assert isinstance(manifest, dict)
    if schema_version is None:
        manifest.pop("schema_version")
    else:
        manifest["schema_version"] = schema_version

    response = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "invalid-schema"},
        json=request,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "IMPORT_CONTRACT_INVALID"


@pytest.mark.parametrize("idempotency_key", [None, "", "has space", "slash/value", "x" * 129])
def test_create_rejects_missing_or_invalid_idempotency_key(
    client: TestClient,
    auth_headers: dict[str, str],
    valid_request: dict[str, object],
    idempotency_key: str | None,
) -> None:
    headers = dict(auth_headers)
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key

    response = client.post(
        "/api/v1/imports",
        headers=headers,
        json=_request_with_seeded_batch(client, valid_request),
    )

    assert response.status_code == 422


def test_create_rejects_extra_request_fields(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    request = _request_with_seeded_batch(client, valid_request)
    request["unexpected"] = "must-not-be-accepted"

    response = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "extra-field"},
        json=request,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "batch_status",
    [
        UploadBatchStatus.OPEN,
        UploadBatchStatus.PARTIALLY_UPLOADED,
        UploadBatchStatus.READY_TO_CONFIRM,
        UploadBatchStatus.BLOCKED,
        UploadBatchStatus.EXPIRED,
    ],
)
def test_create_rejects_unconfirmed_batch_without_persistence(
    client: TestClient,
    auth_headers: dict[str, str],
    valid_request: dict[str, object],
    batch_status: UploadBatchStatus,
) -> None:
    request = _request_with_seeded_batch(client, valid_request)
    session_factory = client.app.state.container.session_factory
    with session_factory.begin() as session:
        batch_id = UUID(str(request["upload_batch_id"]))
        batch = session.get(UploadBatch, batch_id)
        assert batch is not None
        batch.status = batch_status
    before = _record_counts(client)

    response = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "unconfirmed-batch"},
        json=request,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "UPLOAD_BATCH_INCOMPLETE"
    assert _record_counts(client) == before


def test_public_view_normalizes_next_retry_at_to_utc(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    created = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "next-retry"},
        json=_request_with_seeded_batch(client, valid_request),
    )
    assert created.status_code == 201
    job_id = UUID(created.json()["id"])
    with client.app.state.container.session_factory.begin() as session:
        job = session.get(ImportJob, job_id)
        assert job is not None
        job.status = ImportJobStatus.FAILED_RETRYABLE
        job.attempt_count = 1
        job.last_error_code = "DATABASE_TEMPORARILY_UNAVAILABLE"
        job.next_retry_at = datetime(2026, 7, 25, 12, 30)

    response = client.get(f"/api/v1/imports/{job_id}")

    assert response.status_code == 200
    assert response.json()["next_retry_at"] == "2026-07-25T12:30:00Z"


def test_cross_account_get_and_post_are_indistinguishable_from_nonexistent_batch(
    client: TestClient, auth_headers: dict[str, str], valid_request: dict[str, object]
) -> None:
    other_job_id, other_batch_id = _seed_other_account_job(client)
    before = _record_counts(client)

    cross_account_get = client.get(f"/api/v1/imports/{other_job_id}")
    missing_get = client.get(f"/api/v1/imports/{uuid4()}")
    cross_account_request = deepcopy(valid_request)
    cross_account_request["upload_batch_id"] = str(other_batch_id)
    missing_request = deepcopy(valid_request)
    missing_request["upload_batch_id"] = str(uuid4())
    cross_account_post = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "other-account"},
        json=cross_account_request,
    )
    missing_post = client.post(
        "/api/v1/imports",
        headers={**auth_headers, "Idempotency-Key": "missing-batch"},
        json=missing_request,
    )

    assert cross_account_get.status_code == missing_get.status_code == 404
    assert cross_account_get.json() == missing_get.json() == {
        "code": "IMPORT_NOT_FOUND",
        "message": "导入任务不存在",
    }
    assert cross_account_post.status_code == missing_post.status_code == 409
    assert cross_account_post.json() == missing_post.json() == {
        "code": "IMPORT_ACCOUNT_SCOPE_MISMATCH",
        "message": "导入范围校验失败",
    }
    assert _record_counts(client) == before


def test_unrelated_integrity_error_is_not_masked_by_existing_job(
    client: TestClient, valid_request: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_other_account_job(client)
    session_factory = client.app.state.container.session_factory
    with session_factory() as session:
        service = ImportService(
            session=session,
            repository=ImportRepository(session),
            upload_batch_repository=UploadBatchRepository(session),
            audit_service=AuditService(),
        )
        original_flush = session.flush

        def raise_foreign_key_error(*_args: object, **_kwargs: object) -> None:
            raise IntegrityError(
                "INSERT INTO import_jobs",
                {},
                sqlite3.IntegrityError("FOREIGN KEY constraint failed"),
            )

        monkeypatch.setattr(session, "flush", raise_foreign_key_error)
        with pytest.raises(IntegrityError):
            service.create(
                account_id=client.app.state.test_principal.account_id,
                actor_id=client.app.state.test_principal.account_id,
                idempotency_key="unrelated-integrity-error",
                request_id="integrity-error-trace",
                upload_batch_id=UUID(str(_request_with_seeded_batch(client, valid_request)["upload_batch_id"])),
                manifest=valid_request["manifest"],
            )
        monkeypatch.setattr(session, "flush", original_flush)


def _record_counts(client: TestClient) -> tuple[int, int, int]:
    with client.app.state.container.session_factory() as session:
        return tuple(
            int(session.scalar(select(func.count(model.id))) or 0)
            for model in (ImportJob, ImportJobTransition, AuditEvent)
        )


def _seed_other_account_job(client: TestClient) -> tuple[UUID, UUID]:
    account_id = uuid4()
    batch_id = uuid4()
    job_id = uuid4()
    now = datetime.now(UTC)
    with client.app.state.container.session_factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"other-{account_id}@example.com",
                password_hash="not-a-real-password-hash",
            )
        )
        session.add(
            UploadBatch(
                id=batch_id,
                snapshot_id=uuid4(),
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="123456",
                idempotency_key="other-batch",
                request_digest="c" * 64,
                status=UploadBatchStatus.CONFIRMED,
                item_count=1,
                total_byte_size=123,
                cleanup_after=now + timedelta(days=7),
                confirmed_at=now,
            )
        )
        session.add(
            ImportJob(
                id=job_id,
                account_id=account_id,
                upload_batch_id=batch_id,
                idempotency_key="other-job",
                request_digest="d" * 64,
                manifest_schema_version="1.1",
                manifest_semantic_digest="e" * 64,
                manifest_json={"schema_version": "1.1"},
                status=ImportJobStatus.READY_TO_CONFIRM,
                created_at=now,
                updated_at=now,
            )
        )
    return job_id, batch_id
