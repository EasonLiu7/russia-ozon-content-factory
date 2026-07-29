from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.container import AppContainer
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.modules.accounts.models import Account
from app.modules.accounts.router import get_current_principal
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)
from tests.accounts.fixtures import FakeObjectStorage
from tests.tenancy.helpers import install_tenant_override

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
    install_tenant_override(application, lambda: application.state.test_principal)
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


def request_with_seeded_batch(
    client: TestClient, valid_request: dict[str, object]
) -> dict[str, object]:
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
