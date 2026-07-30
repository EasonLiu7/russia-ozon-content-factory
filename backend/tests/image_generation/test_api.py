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
from app.modules.image_generation.models import GeneratedImageAsset, ImageGenerationJob
from app.modules.publication.ozon_provider import OzonTargetSnapshot
from app.modules.publication.router import get_ozon_client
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

    listed = image_api_client.get(f"/api/v1/products/{PRODUCT_ID}/image-generation-jobs")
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


def test_batch_api_creates_multiple_costed_jobs_atomically(
    image_api_client: TestClient,
) -> None:
    response = image_api_client.post(
        f"/api/v1/products/{PRODUCT_ID}/image-generation-jobs/batch",
        headers={"Origin": ORIGIN, "Idempotency-Key": "batch-1"},
        json={
            "items": [
                {
                    "content_package_id": str(CONTENT_PACKAGE_ID),
                    "sku_id": None,
                    "image_type": "MAIN",
                    "quantity": 2,
                    "prompt": "白底主图",
                    "size": "2048x2048",
                    "quality": "medium",
                    "output_format": "png",
                },
                {
                    "content_package_id": str(CONTENT_PACKAGE_ID),
                    "sku_id": None,
                    "image_type": "LIFESTYLE",
                    "quantity": 1,
                    "prompt": "生活方式场景图",
                    "size": "1536x1024",
                    "quality": "medium",
                    "output_format": "png",
                },
            ]
        },
    )

    assert response.status_code == 201
    assert response.json()["job_count"] == 2
    assert response.json()["total_quantity"] == 3
    assert response.json()["estimated_cost_microunits"] == 900_000
    assert response.json()["external_calls_started"] is False


def test_asset_review_and_freeze_produces_immutable_preview_package(
    image_api_client: TestClient,
) -> None:
    factory = image_api_client.app.state.container.session_factory
    with factory.begin() as session:
        job = ImageGenerationJob(
            organization_id=UUID(int=1),
            account_id=ACCOUNT_ID,
            source_product_id=PRODUCT_ID,
            content_package_id=CONTENT_PACKAGE_ID,
            sku_id=None,
            image_type="MAIN",
            quantity=1,
            prompt="approved product image",
            prompt_version="image-gpt2-v1",
            provider_profile="gpt-image-2-official-key",
            provider_model="gpt-image-2",
            size="1024x1024",
            quality="medium",
            output_format="png",
            estimated_cost_microunits=300_000,
            price_currency="CNY",
            price_version="marketplace-reference-2026-07",
            status="SUCCEEDED",
            idempotency_key="asset-job",
            created_by_account_id=ACCOUNT_ID,
        )
        session.add(job)
        session.flush()
        asset = GeneratedImageAsset(
            organization_id=UUID(int=1),
            account_id=ACCOUNT_ID,
            generation_job_id=job.id,
            version=1,
            object_key="private/generated/test.png",
            sha256_hex="b" * 64,
            content_type="image/png",
            byte_size=1024,
            width_px=1024,
            height_px=1024,
            provider_response_digest="c" * 64,
            quality_findings_json=[],
            status="GENERATED",
            row_version=1,
        )
        session.add(asset)
        session.flush()
        asset_id = asset.id

    reviewed = image_api_client.post(
        f"/api/v1/image-assets/{asset_id}/review",
        headers={"Origin": ORIGIN},
        json={
            "decision": "APPROVE",
            "reason": "人工确认商品事实与画面一致",
            "expected_row_version": 1,
        },
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "APPROVED"
    assert reviewed.json()["quality_passed"] is True

    frozen = image_api_client.post(
        f"/api/v1/image-assets/{asset_id}/packages",
        headers={"Origin": ORIGIN, "Idempotency-Key": "freeze-asset-1"},
    )
    assert frozen.status_code == 201
    assert frozen.json()["external_write"] is False
    assert frozen.json()["payload"]["sha256_hex"] == "b" * 64

    replay = image_api_client.post(
        f"/api/v1/image-assets/{asset_id}/packages",
        headers={"Origin": ORIGIN, "Idempotency-Key": "freeze-asset-1"},
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == frozen.json()["id"]


def test_ozon_publication_dry_run_never_performs_external_write(
    image_api_client: TestClient,
) -> None:
    response = image_api_client.post(
        f"/api/v1/products/{PRODUCT_ID}/publication-dry-runs",
        headers={"Origin": ORIGIN, "Idempotency-Key": "ozon-dry-run-1"},
        json={
            "content_package_id": str(CONTENT_PACKAGE_ID),
            "image_package_ids": [],
            "platform": "OZON",
            "store_reference": "future-store",
            "category_id": "17028922",
            "type_id": "17028923",
            "offer_id": "GX-TEST-001",
            "price": "1990.00",
            "currency": "RUB",
        },
    )

    assert response.status_code == 201
    assert response.json()["mode"] == "DRY_RUN"
    assert response.json()["external_write"] is False
    assert response.json()["status"] == "BLOCKED"
    assert response.json()["validations"] == [
        {"code": "OZON_IMAGE_REQUIRED", "severity": "BLOCKING"}
    ]


class FakeOzonClient:
    def connection_snapshot(self) -> OzonTargetSnapshot:
        return self.validate_target(
            store_reference="ozon-test",
            description_category_id="17028922",
            type_id="17028923",
        )

    def validate_target(
        self,
        *,
        store_reference: str,
        description_category_id: str,
        type_id: str,
    ) -> OzonTargetSnapshot:
        assert store_reference == "ozon-test"
        assert description_category_id == "17028922"
        assert type_id == "17028923"
        return OzonTargetSnapshot(
            store_reference="ozon-test",
            seller_id="1234567",
            seller_name="Test Seller",
            warehouse_count=1,
            description_category_id="17028922",
            type_id="17028923",
            category_name="Organizers",
        )


def test_ozon_provider_status_and_dry_run_include_real_read_only_validation(
    image_api_client: TestClient,
) -> None:
    image_api_client.app.state.settings.ozon_read_enabled = True
    image_api_client.app.dependency_overrides[get_ozon_client] = FakeOzonClient

    status = image_api_client.get("/api/v1/ozon/provider-status")

    assert status.status_code == 200
    assert status.json() == {
        "enabled": True,
        "configured": True,
        "connected": True,
        "store_reference": "ozon-test",
        "seller_id": "1234567",
        "seller_name": "Test Seller",
        "warehouse_count": 1,
        "external_write": False,
    }
    response = image_api_client.post(
        f"/api/v1/products/{PRODUCT_ID}/publication-dry-runs",
        headers={"Origin": ORIGIN, "Idempotency-Key": "ozon-real-read-dry-run-1"},
        json={
            "content_package_id": str(CONTENT_PACKAGE_ID),
            "image_package_ids": [],
            "platform": "OZON",
            "store_reference": "ozon-test",
            "category_id": "17028922",
            "type_id": "17028923",
            "offer_id": "GX-TEST-002",
            "price": "1990.00",
            "currency": "RUB",
        },
    )

    assert response.status_code == 201
    assert response.json()["external_write"] is False
    assert response.json()["payload"]["ozon_read_validation"] == {
        "seller_id": "1234567",
        "warehouse_count": 1,
        "description_category_id": "17028922",
        "type_id": "17028923",
        "category_name": "Organizers",
    }
    assert response.json()["validations"] == [
        {"code": "OZON_IMAGE_REQUIRED", "severity": "BLOCKING"},
        {"code": "OZON_TARGET_READ_VERIFIED", "severity": "INFO"},
    ]
