from __future__ import annotations

from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.container import AppContainer
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.modules.accounts.models import Account
from app.modules.accounts.router import get_current_principal
from app.modules.audit.models import AuditEvent
from app.modules.storage.models import UploadBatch, UploadBatchStatus
from app.modules.storage.router import get_upload_batch_service
from app.modules.storage.types import StoredObjectMetadata
from tests.accounts.fixtures import FakeObjectStorage
from tests.tenancy.helpers import install_tenant_override


ORIGIN = "http://127.0.0.1:5173"
SHA256 = "a" * 64
APPROVED_ERROR_STATUSES = {
    "UPLOAD_BATCH_LIMIT_EXCEEDED": 422,
    "UPLOAD_PENDING_QUOTA_EXCEEDED": 409,
    "UPLOAD_FILE_TYPE_REJECTED": 422,
    "UPLOAD_SIZE_EXCEEDED": 422,
    "UPLOAD_CHECKSUM_MISMATCH": 422,
    "UPLOAD_OBJECT_CONFLICT": 409,
    "UPLOAD_URL_EXPIRED": 409,
    "UPLOAD_BATCH_INCOMPLETE": 409,
    "UPLOAD_INVALID_STATE": 409,
    "IDEMPOTENCY_KEY_REUSED": 409,
    "STORAGE_TEMPORARILY_UNAVAILABLE": 503,
}


class SyntheticDomainError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class FailingUploadBatchService:
    def __init__(self, code: str) -> None:
        self.code = code

    def create(self, **_kwargs):
        raise SyntheticDomainError(self.code)

    def get_batch(self, **_kwargs):
        raise SyntheticDomainError(self.code)

    def refresh(self, **_kwargs):
        raise SyntheticDomainError(self.code)

    def confirm(self, **_kwargs):
        raise SyntheticDomainError(self.code)
@pytest.fixture()
def owner() -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        account_id=uuid4(),
        email_normalized="owner@example.com",
        roles=frozenset({"operator"}),
        capabilities=frozenset({"import:create", "import:confirm"}),
    )


@pytest.fixture()
def api(
    test_settings,
    session: Session,
    owner: AuthenticatedPrincipal,
    fake_object_storage: FakeObjectStorage,
) -> tuple[TestClient, sessionmaker[Session]]:
    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    with factory.begin() as database_session:
        database_session.add(
            Account(
                id=owner.account_id,
                email_normalized=owner.email_normalized,
                password_hash="not-a-real-password-hash",
            )
        )
    container = AppContainer(
        settings=test_settings,
        session_factory=factory,
        redis_client=cast(object, object()),
        object_storage=fake_object_storage,
    )
    application = create_app(settings=test_settings, container=container)
    application.state.test_principal = owner
    application.dependency_overrides[get_current_principal] = lambda: application.state.test_principal
    install_tenant_override(application, lambda: application.state.test_principal)
    return TestClient(application), factory


def _declaration() -> dict[str, object]:
    return {
        "client_id": "image-1",
        "filename": "image.jpg",
        "content_type": "image/jpeg",
        "byte_size": 8,
        "sha256": SHA256,
    }


def _create_batch(client: TestClient, *, idempotency_key: str = "upload-1"):
    return client.post(
        "/api/v1/storage/upload-batches",
        headers={
            "Origin": ORIGIN,
            "Idempotency-Key": idempotency_key,
            "X-Request-ID": "storage-create-trace",
        },
        json={"supplier_product_id": "123456", "items": [_declaration()]},
    )


def test_four_authenticated_routes_use_real_service_and_database(
    api, fake_object_storage: FakeObjectStorage
) -> None:
    client, _factory = api

    created = _create_batch(client)
    assert created.status_code == 201
    batch_id = created.json()["batch_id"]
    assert created.headers["X-Request-ID"] == "storage-create-trace"

    fetched = client.get(f"/api/v1/storage/upload-batches/{batch_id}")
    refreshed = client.post(
        f"/api/v1/storage/upload-batches/{batch_id}/refresh",
        headers={"Origin": ORIGIN},
        json={"client_ids": ["image-1"]},
    )
    item = created.json()["items"][0]
    fake_object_storage.objects[item["object_key"]] = StoredObjectMetadata(
        byte_size=8,
        content_type="image/jpeg",
        checksum_sha256_base64=item["checksum_sha256_base64"],
    )
    confirmed = client.post(
        f"/api/v1/storage/upload-batches/{batch_id}/confirm",
        headers={"Origin": ORIGIN},
        json={"client_ids": ["image-1"]},
    )

    assert fetched.status_code == 200
    assert fetched.json()["items"][0].get("upload_url") is None
    assert refreshed.status_code == 200
    assert refreshed.json()["items"][0]["upload_url"].startswith("https://storage.example.invalid/")
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["items"][0]["result"] == "confirmed"


def test_create_uses_presign_ttl_from_runtime_settings(
    api, fake_object_storage: FakeObjectStorage
) -> None:
    client, _factory = api
    client.app.state.container.settings.s3_presign_seconds = 37

    response = _create_batch(client, idempotency_key="runtime-presign-ttl")

    assert response.status_code == 201
    assert fake_object_storage.presign_expiration_seconds == [37]


def test_create_requires_cookie_session(
    test_settings, session: Session, fake_object_storage: FakeObjectStorage
) -> None:
    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    application = create_app(
        settings=test_settings,
        container=AppContainer(
            settings=test_settings,
            session_factory=factory,
            redis_client=cast(object, object()),
            object_storage=fake_object_storage,
        ),
    )

    response = _create_batch(TestClient(application))

    assert response.status_code == 401
    assert response.json() == {"code": "SESSION_INVALID", "message": "会话无效或已过期"}


def test_wrong_origin_is_rejected_before_storage(api, fake_object_storage) -> None:
    client, _factory = api

    response = client.post(
        "/api/v1/storage/upload-batches",
        headers={"Origin": "https://attacker.example", "Idempotency-Key": "origin-1"},
        json={"supplier_product_id": "123456", "items": [_declaration()]},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "ORIGIN_REJECTED"
    assert fake_object_storage.presign_calls == []


@pytest.mark.parametrize("value", [None, "", "contains space", "x" * 129, "slash/value"])
def test_create_rejects_missing_or_invalid_idempotency_key(api, value: str | None) -> None:
    client, _factory = api
    headers = {"Origin": ORIGIN}
    if value is not None:
        headers["Idempotency-Key"] = value

    response = client.post(
        "/api/v1/storage/upload-batches",
        headers=headers,
        json={"supplier_product_id": "123456", "items": [_declaration()]},
    )

    assert response.status_code == 422


def test_storage_request_models_reject_extra_fields(api) -> None:
    client, _factory = api
    create_response = client.post(
        "/api/v1/storage/upload-batches",
        headers={"Origin": ORIGIN, "Idempotency-Key": "extra-1"},
        json={
            "supplier_product_id": "123456",
            "items": [_declaration()],
            "authorization": "raw-credential-must-not-be-echoed",
        },
    )

    assert create_response.status_code == 422
    assert create_response.json() == {
        "code": "REQUEST_VALIDATION_FAILED",
        "message": "请求参数无效",
    }
    assert "raw-credential-must-not-be-echoed" not in create_response.text


def test_create_rejects_duplicate_content_identity_without_echoing_item_values(api) -> None:
    client, _factory = api
    duplicate = _declaration()
    duplicate.update(
        {
            "client_id": "private-duplicate-client",
            "filename": "private-duplicate-name.jpg",
        }
    )

    response = client.post(
        "/api/v1/storage/upload-batches",
        headers={"Origin": ORIGIN, "Idempotency-Key": "duplicate-content-api"},
        json={"supplier_product_id": "123456", "items": [_declaration(), duplicate]},
    )

    assert response.status_code == 422
    assert response.json() == {
        "code": "REQUEST_VALIDATION_FAILED",
        "message": "请求参数无效",
    }
    assert "private-duplicate-client" not in response.text
    assert "private-duplicate-name.jpg" not in response.text
    assert SHA256 not in response.text


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (lambda payload: payload["items"].extend([_declaration() for _ in range(200)]),
         "UPLOAD_BATCH_LIMIT_EXCEEDED"),
        (lambda payload: payload["items"][0].update(content_type="image/gif"),
         "UPLOAD_FILE_TYPE_REJECTED"),
        (lambda payload: payload["items"][0].update(byte_size=50 * 1024 * 1024 + 1),
         "UPLOAD_SIZE_EXCEEDED"),
        (lambda payload: payload["items"][0].update(sha256="not-a-sha256"),
         "UPLOAD_CHECKSUM_MISMATCH"),
    ],
)
def test_storage_contract_errors_return_stable_codes(api, mutate, expected_code: str) -> None:
    client, _factory = api
    payload = {"supplier_product_id": "123456", "items": [_declaration()]}
    mutate(payload)

    response = client.post(
        "/api/v1/storage/upload-batches",
        headers={"Origin": ORIGIN, "Idempotency-Key": f"validation-{expected_code}"},
        json=payload,
    )

    assert response.status_code == 422
    assert response.json()["code"] == expected_code
    assert set(response.json()) == {"code", "message"}


def test_batch_total_size_limit_uses_stable_upload_size_code(api) -> None:
    client, _factory = api
    items = []
    for index in range(42):
        declaration = _declaration()
        declaration.update(
            client_id=f"image-{index}",
            byte_size=50 * 1024 * 1024,
            sha256=f"{index:064x}",
        )
        items.append(declaration)

    response = client.post(
        "/api/v1/storage/upload-batches",
        headers={"Origin": ORIGIN, "Idempotency-Key": "batch-total-size"},
        json={"supplier_product_id": "123456", "items": items},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "UPLOAD_SIZE_EXCEEDED"


@pytest.mark.parametrize("code", APPROVED_ERROR_STATUSES)
def test_each_approved_domain_error_is_consistent_across_all_four_routes(api, code: str) -> None:
    client, _factory = api
    client.app.dependency_overrides[get_upload_batch_service] = lambda: FailingUploadBatchService(
        code
    )
    safe_client = TestClient(client.app, raise_server_exceptions=False)
    batch_id = uuid4()
    requests = [
        lambda: safe_client.post(
            "/api/v1/storage/upload-batches",
            headers={"Origin": ORIGIN, "Idempotency-Key": "mapped-error"},
            json={"supplier_product_id": "123456", "items": [_declaration()]},
        ),
        lambda: safe_client.get(f"/api/v1/storage/upload-batches/{batch_id}"),
        lambda: safe_client.post(
            f"/api/v1/storage/upload-batches/{batch_id}/refresh",
            headers={"Origin": ORIGIN},
            json={"client_ids": ["image-1"]},
        ),
        lambda: safe_client.post(
            f"/api/v1/storage/upload-batches/{batch_id}/confirm",
            headers={"Origin": ORIGIN},
            json={"client_ids": ["image-1"]},
        ),
    ]

    responses = [request() for request in requests]

    assert {response.status_code for response in responses} == {
        APPROVED_ERROR_STATUSES[code]
    }
    assert all(response.json()["code"] == code for response in responses)
    assert all(set(response.json()) == {"code", "message"} for response in responses)


def test_other_accounts_and_missing_batches_share_same_404(api, owner) -> None:
    client, _factory = api
    batch_id = _create_batch(client, idempotency_key="owner-hide-1").json()["batch_id"]
    missing_id = uuid4()

    client.app.state.test_principal = AuthenticatedPrincipal(
        account_id=uuid4(),
        email_normalized="other@example.com",
        roles=frozenset({"operator"}),
        capabilities=frozenset({"import:create"}),
    )
    hidden = client.get(f"/api/v1/storage/upload-batches/{batch_id}")
    missing = client.get(f"/api/v1/storage/upload-batches/{missing_id}")

    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json() == {
        "code": "UPLOAD_BATCH_NOT_FOUND",
        "message": "上传批次不存在",
    }


def test_capability_denial_is_audited_and_does_not_call_storage(
    api, fake_object_storage
) -> None:
    client, factory = api
    principal = client.app.state.test_principal
    client.app.state.test_principal = AuthenticatedPrincipal(
        account_id=principal.account_id,
        email_normalized=principal.email_normalized,
        roles=frozenset(),
        capabilities=frozenset(),
    )

    response = _create_batch(client, idempotency_key="denied-1")

    with factory() as database_session:
        events = database_session.query(AuditEvent).all()
        batches = database_session.query(UploadBatch).all()
    assert response.status_code == 403
    assert response.json()["code"] == "CAPABILITY_REQUIRED"
    assert [(event.action, event.context) for event in events] == [
        ("authorization.capability_denied", {"capability": "import:create"})
    ]
    assert batches == []
    assert fake_object_storage.presign_calls == []


def test_confirm_requires_import_confirm_not_import_create(api) -> None:
    client, factory = api
    batch_id = _create_batch(client, idempotency_key="confirm-capability-1").json()["batch_id"]
    principal = client.app.state.test_principal
    client.app.state.test_principal = AuthenticatedPrincipal(
        account_id=principal.account_id,
        email_normalized=principal.email_normalized,
        roles=frozenset({"operator"}),
        capabilities=frozenset({"import:create"}),
    )

    response = client.post(
        f"/api/v1/storage/upload-batches/{batch_id}/confirm",
        headers={"Origin": ORIGIN, "X-Request-ID": "confirm-denied-trace"},
        json={"client_ids": ["image-1"]},
    )

    with factory() as database_session:
        event = (
            database_session.query(AuditEvent)
            .filter(AuditEvent.action == "authorization.capability_denied")
            .one()
        )
    assert response.status_code == 403
    assert event.context == {"capability": "import:confirm"}
    assert event.request_id == response.headers["X-Request-ID"] == "confirm-denied-trace"


def test_storage_failure_is_sanitized_and_rolls_back_service_and_audit(
    api, fake_object_storage
) -> None:
    client, factory = api
    fake_object_storage.unavailable = True

    response = _create_batch(client, idempotency_key="rollback-1")

    with factory() as database_session:
        assert database_session.query(UploadBatch).count() == 0
        assert database_session.query(AuditEvent).count() == 0
    body = response.text
    assert response.status_code == 503
    assert response.json() == {
        "code": "STORAGE_TEMPORARILY_UNAVAILABLE",
        "message": "对象存储服务暂时不可用",
    }
    assert "private endpoint" not in body
    assert "X-Amz" not in body
    assert "Credential" not in body
    assert "Signature" not in body


def test_confirm_object_conflict_returns_409_and_commits_blocking_audit(
    api, fake_object_storage: FakeObjectStorage
) -> None:
    client, factory = api
    created = _create_batch(client, idempotency_key="confirm-conflict")
    payload = created.json()
    item = payload["items"][0]
    fake_object_storage.objects[item["object_key"]] = StoredObjectMetadata(
        byte_size=8,
        content_type="image/jpeg",
        checksum_sha256_base64="different-server-checksum",
    )
    response = client.post(
        f"/api/v1/storage/upload-batches/{payload['batch_id']}/confirm",
        headers={"Origin": ORIGIN},
        json={"client_ids": ["image-1"]},
    )

    with factory() as database_session:
        batch = database_session.get(UploadBatch, UUID(payload["batch_id"]))
        conflict_events = (
            database_session.query(AuditEvent)
            .filter(AuditEvent.action == "storage.upload_item.status_changed")
            .all()
        )
    assert response.status_code == 409
    assert response.json()["code"] == "UPLOAD_OBJECT_CONFLICT"
    assert batch is not None and batch.status is UploadBatchStatus.BLOCKED
    assert any(event.context.get("failure_code") == "UPLOAD_OBJECT_CONFLICT" for event in conflict_events)


def test_confirm_storage_unavailable_returns_sanitized_503(api, fake_object_storage) -> None:
    client, _factory = api
    created = _create_batch(client, idempotency_key="confirm-storage-outage")
    fake_object_storage.unavailable = True

    response = client.post(
        f"/api/v1/storage/upload-batches/{created.json()['batch_id']}/confirm",
        headers={"Origin": ORIGIN},
        json={"client_ids": ["image-1"]},
    )

    assert response.status_code == 503
    assert response.json() == {
        "code": "STORAGE_TEMPORARILY_UNAVAILABLE",
        "message": "对象存储服务暂时不可用",
    }
    assert "private storage exception" not in response.text


def test_confirm_late_storage_failure_rolls_back_prior_item_and_audit(
    api, fake_object_storage: FakeObjectStorage
) -> None:
    client, factory = api
    second = _declaration()
    second.update(client_id="image-2", filename="image-2.jpg", sha256="b" * 64)
    created = client.post(
        "/api/v1/storage/upload-batches",
        headers={"Origin": ORIGIN, "Idempotency-Key": "confirm-late-outage"},
        json={"supplier_product_id": "123456", "items": [_declaration(), second]},
    )
    payload = created.json()
    first_item, second_item = payload["items"]
    fake_object_storage.objects[first_item["object_key"]] = StoredObjectMetadata(
        byte_size=8,
        content_type="image/jpeg",
        checksum_sha256_base64=first_item["checksum_sha256_base64"],
    )
    fake_object_storage.unavailable_keys.add(second_item["object_key"])

    response = client.post(
        f"/api/v1/storage/upload-batches/{payload['batch_id']}/confirm",
        headers={"Origin": ORIGIN},
        json={"client_ids": ["image-1", "image-2"]},
    )

    with factory() as database_session:
        batch = database_session.get(UploadBatch, UUID(payload["batch_id"]))
        events = database_session.query(AuditEvent).all()
        assert batch is not None
        item_statuses = {item.client_id: item.status.value for item in batch.items}
    assert response.status_code == 503
    assert batch.status is UploadBatchStatus.OPEN
    assert item_statuses == {"image-1": "pending", "image-2": "pending"}
    assert [event.action for event in events] == ["storage.upload_batch.created"]


def test_success_audit_excludes_presigned_url_headers_and_credentials(
    api, test_settings, caplog
) -> None:
    client, factory = api

    response = _create_batch(client, idempotency_key="audit-secret-1")

    with factory() as database_session:
        event = database_session.query(AuditEvent).one()
    serialized_audit = str(event.context)
    assert response.status_code == 201
    assert event.request_id == response.headers["X-Request-ID"] == "storage-create-trace"
    for forbidden in (
        "upload_url",
        "required_headers",
        "X-Amz",
        "Signature",
        test_settings.s3_access_key_id,
        test_settings.s3_secret_access_key,
    ):
        assert forbidden not in serialized_audit
        assert forbidden not in caplog.text
    assert test_settings.s3_access_key_id not in response.text
    assert test_settings.s3_secret_access_key not in response.text


@pytest.mark.parametrize(("code", "status_code"), APPROVED_ERROR_STATUSES.items())
def test_approved_error_codes_have_stable_mapping(code: str, status_code: int) -> None:
    from app.modules.storage.router import domain_api_error

    error = domain_api_error(code)

    assert error.code == code
    assert error.status_code == status_code
    assert error.message
