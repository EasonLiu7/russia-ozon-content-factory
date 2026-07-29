from __future__ import annotations

from collections.abc import Iterator
from typing import cast
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.container import AppContainer
from app.core.database import Base
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.model_registry import register_models
from app.modules.accounts.models import Account
from app.modules.accounts.router import get_current_principal
from app.modules.content.models import ContentPackage
from tests.production.fixtures import make_product
from tests.tenancy.helpers import install_tenant_override

ORIGIN = "http://127.0.0.1:5173"
ACCOUNT_ID = UUID(int=501)
PRODUCT_ID = UUID(int=502)
CONTENT_PACKAGE_ID = UUID(int=503)


@pytest.fixture()
def image_api_client(test_settings) -> Iterator[TestClient]:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory.begin() as session:
        session.add(
            Account(
                id=ACCOUNT_ID,
                email_normalized="image-owner@example.test",
                password_hash="hash",
            )
        )
        session.add(
            make_product(
                account_id=ACCOUNT_ID,
                product_id=PRODUCT_ID,
                supplier_product_id="123456789",
            )
        )
        session.add(
            ContentPackage(
                id=CONTENT_PACKAGE_ID,
                organization_id=UUID(int=1),
                account_id=ACCOUNT_ID,
                source_product_id=PRODUCT_ID,
                content_draft_id=uuid4(),
                content_draft_version=1,
                digest="a" * 64,
                payload_json={"language": "ru-RU", "title": "Органайзер"},
                idempotency_key="content-package-1",
                frozen_by_account_id=ACCOUNT_ID,
            )
        )
    application = create_app(
        settings=test_settings,
        container=AppContainer(
            settings=test_settings,
            session_factory=factory,
            redis_client=cast(object, object()),
        ),
    )
    principal = AuthenticatedPrincipal(
        account_id=ACCOUNT_ID,
        email_normalized="image-owner@example.test",
        roles=frozenset({"reviewer"}),
        capabilities=frozenset(
            {"product:read", "content:edit", "content:approve", "version:freeze"}
        ),
    )
    application.dependency_overrides[get_current_principal] = lambda: principal
    install_tenant_override(application, lambda: principal)
    try:
        yield TestClient(application, raise_server_exceptions=True)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_provider_status_is_safe_and_does_not_expose_configuration(
    image_api_client: TestClient,
) -> None:
    response = image_api_client.get("/api/v1/image-generation/provider-status")

    assert response.status_code == 200
    assert response.json() == {
        "enabled": False,
        "configured": False,
        "model": "gpt-image-2",
        "profile": "gpt-image-2-official-key",
        "external_calls_allowed": False,
    }
    assert "api_key" not in response.text
    assert "base_url" not in response.text


def test_image_job_api_creates_and_lists_a_costed_job(
    image_api_client: TestClient,
) -> None:
    created = image_api_client.post(
        f"/api/v1/products/{PRODUCT_ID}/image-generation-jobs",
        headers={"Origin": ORIGIN, "Idempotency-Key": "job-1"},
        json={
            "content_package_id": str(CONTENT_PACKAGE_ID),
            "sku_id": None,
            "image_type": "MAIN",
            "quantity": 2,
            "prompt": "保持商品事实不变，生成俄语电商白底主图",
            "size": "2048x2048",
            "quality": "medium",
            "output_format": "png",
        },
    )

    assert created.status_code == 201
    assert created.json()["estimated_cost_microunits"] == 600_000
    assert created.json()["external_call_started"] is False

    listed = image_api_client.get(
        f"/api/v1/products/{PRODUCT_ID}/image-generation-jobs"
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [created.json()["id"]]


def test_image_job_api_requires_content_edit_capability(
    image_api_client: TestClient,
) -> None:
    principal = AuthenticatedPrincipal(
        account_id=ACCOUNT_ID,
        email_normalized="image-owner@example.test",
        roles=frozenset({"viewer"}),
        capabilities=frozenset({"product:read"}),
    )
    image_api_client.app.dependency_overrides[get_current_principal] = lambda: principal
    install_tenant_override(image_api_client.app, lambda: principal)

    response = image_api_client.post(
        f"/api/v1/products/{PRODUCT_ID}/image-generation-jobs",
        headers={"Origin": ORIGIN, "Idempotency-Key": "job-denied"},
        json={
            "content_package_id": str(CONTENT_PACKAGE_ID),
            "sku_id": None,
            "image_type": "MAIN",
            "quantity": 1,
            "prompt": "synthetic prompt",
            "size": "1024x1024",
            "quality": "medium",
            "output_format": "png",
        },
    )

    assert response.status_code == 403
    assert response.json()["code"] == "CAPABILITY_REQUIRED"


def test_start_endpoint_fails_closed_until_real_provider_is_enabled(
    image_api_client: TestClient,
) -> None:
    created = image_api_client.post(
        f"/api/v1/products/{PRODUCT_ID}/image-generation-jobs",
        headers={"Origin": ORIGIN, "Idempotency-Key": "job-awaiting-provider"},
        json={
            "content_package_id": str(CONTENT_PACKAGE_ID),
            "sku_id": None,
            "image_type": "MAIN",
            "quantity": 1,
            "prompt": "synthetic prompt",
            "size": "1024x1024",
            "quality": "medium",
            "output_format": "png",
        },
    )

    response = image_api_client.post(
        f"/api/v1/image-generation-jobs/{created.json()['id']}/start",
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "AI_IMAGE_PROVIDER_DISABLED"
