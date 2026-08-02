from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.container import AppContainer
from app.core.database import Base
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.model_registry import register_models
from app.modules.accounts.models import Account
from app.modules.accounts.router import get_current_principal
from app.modules.catalog.models import CaptureSnapshot, Sku, SnapshotSku, SourceProduct
from app.modules.catalog.types import (
    SkuIdentityKind,
    SkuLifecycleStatus,
    SnapshotStatus,
)
from app.modules.content.models import ContentDraft, ContentPackage
from app.modules.evidence.models import FactPackage
from app.modules.image_generation.models import ImageGenerationJob
from app.modules.publication.ozon_provider import OzonTargetSnapshot
from app.modules.tenancy.constants import (
    INTERNAL_BUSINESS_SPACE_ID,
    INTERNAL_ORGANIZATION_ID,
)
from app.modules.tenancy.dependencies import require_tenant_context
from app.modules.tenancy.service import TenantContext
from tests.tenancy.helpers import install_tenant_override

ORIGIN = "http://127.0.0.1:5173"
ACCOUNT_ID = UUID(int=9101)


@pytest.fixture()
def client(test_settings) -> Iterator[TestClient]:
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
                email_normalized="merchandising@example.test",
                password_hash="hash",
            )
        )
    app = create_app(
        settings=test_settings,
        container=AppContainer(
            settings=test_settings,
            session_factory=factory,
            redis_client=cast(object, object()),
        ),
    )
    principal = AuthenticatedPrincipal(
        account_id=ACCOUNT_ID,
        email_normalized="merchandising@example.test",
        roles=frozenset({"owner"}),
        capabilities=frozenset({"product:read", "sku:configure", "content:edit"}),
    )
    app.dependency_overrides[get_current_principal] = lambda: principal
    install_tenant_override(app, lambda: principal)
    app.state.test_session_factory = factory
    app.state.test_principal = principal
    try:
        yield TestClient(app)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def post(client: TestClient, path: str, payload: dict[str, object]):
    return client.post(path, json=payload, headers={"Origin": ORIGIN})


def patch(client: TestClient, path: str, payload: dict[str, object]):
    return client.patch(path, json=payload, headers={"Origin": ORIGIN})


def test_source_business_profile_is_editable_versioned_and_conflict_safe(
    client: TestClient,
) -> None:
    created = post(
        client,
        "/api/v1/merchandising/products/self-owned/batch",
        {
            "products": [
                {
                    "product_code": "GX-SOURCE-EDIT-001",
                    "name": "待维护货源商品",
                    "purchase_price": "19.90",
                    "weight_g": "380",
                    "supplier_name": "初始供应商",
                    "variants": [
                        {
                            "sku_code": "GX-SOURCE-EDIT-001-A",
                            "option_values": {"颜色": "蓝色"},
                        }
                    ],
                }
            ]
        },
    ).json()["items"][0]
    source = created["sources"][0]

    updated = patch(
        client,
        f"/api/v1/merchandising/products/{created['id']}/sources/{source['id']}",
        {
            "expected_row_version": 1,
            "title": "人工校正后的 1688 货源标题",
            "supplier_name": "人工维护供应商",
            "purchase_price": "18.65",
            "currency": "CNY",
            "weight_g": "420",
            "dimensions_cm": {"length": "30", "width": "20", "height": "8"},
            "images": [
                "https://cbu01.alicdn.com/img/ibank/source-main.jpg",
                "https://cbu01.alicdn.com/img/ibank/source-detail.jpg",
            ],
            "specifications": {"材质": "牛津布", "颜色": "蓝色"},
            "priority": 1,
        },
    )

    assert updated.status_code == 200
    body = updated.json()
    assert body["row_version"] == 2
    assert body["supplier_name"] == "人工维护供应商"
    assert body["purchase_price"] == "18.6500"
    assert body["business_data"]["title"] == "人工校正后的 1688 货源标题"
    assert body["business_data"]["weight_g"] == "420"
    assert body["business_data"]["images"][0].endswith("source-main.jpg")
    assert body["business_data"]["specifications"]["材质"] == "牛津布"

    revisions = client.get(
        f"/api/v1/merchandising/products/{created['id']}/sources/{source['id']}/revisions"
    )
    assert revisions.status_code == 200
    assert revisions.json()["items"][0]["version"] == 2
    assert revisions.json()["items"][0]["snapshot"]["title"] == "人工校正后的 1688 货源标题"

    conflict = patch(
        client,
        f"/api/v1/merchandising/products/{created['id']}/sources/{source['id']}",
        {"expected_row_version": 1, "purchase_price": "17.00"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "ROW_VERSION_CONFLICT"

    product = client.get(
        f"/api/v1/merchandising/products/{created['id']}"
    ).json()
    assert product["production_summary"]["identity"]["thumbnail_url"].endswith(
        "source-main.jpg"
    )
    assert product["production_summary"]["identity"]["source_title"] == (
        "人工校正后的 1688 货源标题"
    )


def test_automation_draft_is_recoverable_and_manually_editable(client: TestClient) -> None:
    product = post(
        client,
        "/api/v1/merchandising/products/self-owned/batch",
        {
            "products": [{
                "product_code": "GX-AUTO-001",
                "name": "自动化内容商品",
                "purchase_price": "20",
                "weight_g": "500",
                "variants": [{"sku_code": "GX-AUTO-001-A", "option_values": {}}],
            }],
        },
    ).json()["items"][0]
    generated = post(
        client,
        f"/api/v1/merchandising/products/{product['id']}/automation-draft",
        {"platform": "OZON", "target_locale": "ru-RU", "target_market": "RU"},
    )
    assert generated.status_code == 200
    assert generated.json()["automation"]["content_status"] == "FAILED_RECOVERABLE"
    assert generated.json()["automation"]["content_error_code"] == "AI_CONTENT_PROVIDER_DISABLED"
    assert generated.json()["external_write"] is False

    edited = patch(
        client,
        f"/api/v1/merchandising/products/{product['id']}/automation-draft",
        {
            "expected_row_version": generated.json()["row_version"],
            "title": "Органайзер для путешествий",
            "bullet_points": ["Прочный материал", "Удобное хранение"],
            "description": "Практичный органайзер для хранения вещей.",
            "image_urls": ["https://assets.example.test/ru-main.png"],
        },
    )
    assert edited.status_code == 200
    assert edited.json()["automation"]["content_status"] == "MANUALLY_EDITED"
    assert edited.json()["automation"]["manually_edited"] is True
    assert edited.json()["external_write"] is False


def test_automation_run_is_persisted_idempotent_and_never_writes_to_ozon(
    client: TestClient,
) -> None:
    product = post(
        client,
        "/api/v1/merchandising/products/self-owned/batch",
        {
            "products": [{
                "product_code": "AUTO-RUN-1",
                "name": "自动生产运行商品",
                "purchase_price": "20",
                "weight_g": "500",
                "variants": [{"sku_code": "AUTO-RUN-1-A", "option_values": {}}],
            }],
        },
    ).json()["items"][0]
    endpoint = f"/api/v1/merchandising/products/{product['id']}/automation-runs"
    headers = {"Idempotency-Key": "auto-run-source-v1", "Origin": ORIGIN}
    payload = {"platform": "OZON", "target_locale": "ru-RU", "target_market": "RU"}

    first = client.post(endpoint, headers=headers, json=payload)
    second = client.post(endpoint, headers=headers, json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["automation_run"]["id"] == second.json()["automation_run"]["id"]
    assert first.json()["automation_run"]["action"] == "AUTOMATE_PRODUCT"
    assert first.json()["automation"]["steps"]["SOURCE_NORMALIZATION"]["status"] == "COMPLETED"
    assert first.json()["external_write"] is False


def test_automation_run_queues_a_recoverable_market_image_job_after_content_freeze(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_product_id, snapshot_id = _seed_1688_snapshot(
        client,
        supplier_product_id="987654399",
        price="18.50",
        attribute_digest="c" * 64,
    )
    product = post(
        client,
        "/api/v1/merchandising/products/claim-1688",
        {
            "source_product_id": str(source_product_id),
            "snapshot_id": str(snapshot_id),
            "product_code": "GX-AUTO-IMAGE-001",
            "name": "自动生成市场图商品",
        },
    ).json()
    source = product["sources"][0]
    edited = patch(
        client,
        f"/api/v1/merchandising/products/{product['id']}/sources/{source['id']}",
        {
            "expected_row_version": 1,
            "images": ["https://cbu01.alicdn.com/img/ibank/source-main.jpg"],
        },
    )
    assert edited.status_code == 200

    fact_id, draft_id, package_id = uuid4(), uuid4(), uuid4()
    factory = client.app.state.test_session_factory
    with factory.begin() as session:
        session.add(FactPackage(
            id=fact_id,
            organization_id=INTERNAL_ORGANIZATION_ID,
            account_id=ACCOUNT_ID,
            source_product_id=source_product_id,
            version=1,
            digest="d" * 64,
            payload_json={"title_zh": "自动生成市场图商品"},
            idempotency_key="t08-fact-package",
            created_by_account_id=ACCOUNT_ID,
        ))
        session.add(ContentDraft(
            id=draft_id,
            organization_id=INTERNAL_ORGANIZATION_ID,
            account_id=ACCOUNT_ID,
            source_product_id=source_product_id,
            fact_package_id=fact_id,
            fact_package_version=1,
            version=1,
            language="ru-RU",
            provider_mode="AI_ASSISTED",
            prompt_version="ru-product-v1",
            title="Органайзер для хранения",
            bullets_json=["Удобное хранение"],
            description="Органайзер для хранения вещей.",
            specifications_json={},
            blockers_json=[],
            status="APPROVED",
            row_version=2,
            idempotency_key="t08-content-draft",
            created_by_account_id=ACCOUNT_ID,
        ))
        session.add(ContentPackage(
            id=package_id,
            organization_id=INTERNAL_ORGANIZATION_ID,
            account_id=ACCOUNT_ID,
            source_product_id=source_product_id,
            content_draft_id=draft_id,
            content_draft_version=1,
            digest="e" * 64,
            payload_json={"title": "Органайзер для хранения"},
            idempotency_key="t08-content-package",
            frozen_by_account_id=ACCOUNT_ID,
        ))

    settings = client.app.state.settings
    monkeypatch.setattr(settings, "ai_image_enabled", True)
    monkeypatch.setattr(settings, "ai_image_base_url", "https://provider.example.test/v1")
    monkeypatch.setattr(settings, "ai_image_api_key", SecretStr("test-only-key"))
    generated = client.post(
        f"/api/v1/merchandising/products/{product['id']}/automation-runs",
        json={"platform": "OZON", "target_locale": "ru-RU", "target_market": "RU"},
        headers={"Origin": ORIGIN, "Idempotency-Key": "t08-image-run"},
    )
    assert generated.status_code == 200
    image_step = generated.json()["automation"]["steps"]["IMAGE_GENERATION"]
    assert image_step["status"] == "QUEUED"
    assert image_step["content_package_id"] == str(package_id)
    assert image_step["external_write"] is False
    with factory() as session:
        job = session.scalar(select(ImageGenerationJob).where(
            ImageGenerationJob.id == UUID(image_step["job_id"])
        ))
        assert job is not None
        assert job.status == "QUEUED"
        assert job.prompt_version == "market-ru-ozon-v1"


def test_pricing_matches_editable_operation_tool_gates(client: TestClient) -> None:
    product = post(
        client,
        "/api/v1/merchandising/products/self-owned/batch",
        {
            "products": [{
                "product_code": "GX-PRICE-TOOL-001",
                "name": "定价公式商品",
                "purchase_price": "20",
                "weight_g": "500",
                "variants": [{"sku_code": "GX-PRICE-TOOL-001-A", "option_values": {}}],
            }],
        },
    ).json()["items"][0]
    quote = post(
        client,
        f"/api/v1/merchandising/variants/{product['variants'][0]['id']}/pricing-quotes",
        {
            "platform": "OZON", "currency": "RUB", "exchange_rate": "12",
            "exchange_fluctuation_rate": "0.03", "platform_fee_rate": "0.15",
            "logistics_cost": "100", "domestic_shipping_cost": "3",
            "packaging_cost": "2", "label_fee_cny": "1", "other_cost": "0",
            "target_margin_rate": "0.20", "minimum_margin_rate": "0.10",
            "minimum_profit_cny": "8", "price_rounding_step": "5",
            "weight_g": "500", "logistics_route_id": "URAL-TEST",
        },
    )
    assert quote.status_code == 201
    body = quote.json()
    assert Decimal(body["recommended_price"]) % Decimal("5") == 0
    assert body["calculation"]["pricing_template"] == "OZON_OPERATION_TOOL_20260731"
    assert body["calculation"]["logistics_route_id"] == "URAL-TEST"
    assert body["calculation"]["minimum_profit_cny"] == "8"
    assert body["gate"]["passed"] is True


def test_pricing_policy_shipping_rate_and_sku_override_are_persisted_and_versioned(
    client: TestClient,
) -> None:
    product = post(
        client,
        "/api/v1/merchandising/products/self-owned/batch",
        {
            "products": [{
                "product_code": "GX-PRICE-POLICY-001",
                "name": "组织定价策略商品",
                "purchase_price": "20",
                "weight_g": "500",
                "variants": [{"sku_code": "GX-PRICE-POLICY-001-A", "option_values": {}}],
            }],
        },
    ).json()["items"][0]
    policy_payload = {
        "name": "Ozon 俄罗斯标准策略",
        "exchange_rate": "12.5",
        "exchange_fluctuation_rate": "0.03",
        "platform_fee_rate": "0.16",
        "target_margin_rate": "0.25",
        "minimum_margin_rate": "0.12",
        "minimum_profit_cny": "10",
        "domestic_shipping_cost_cny": "3",
        "packaging_cost_cny": "2",
        "label_fee_cny": "1",
        "other_cost_cny": "0",
        "price_rounding_step": "5",
        "currency": "RUB",
    }
    created_policy = client.put(
        "/api/v1/merchandising/pricing/policies/OZON",
        json=policy_payload,
        headers={"Origin": ORIGIN},
    )
    assert created_policy.status_code == 200
    assert created_policy.json()["row_version"] == 1
    assert created_policy.json()["settings"]["minimum_profit_cny"] == "10"

    conflict = client.put(
        "/api/v1/merchandising/pricing/policies/OZON",
        json={**policy_payload, "expected_row_version": 99},
        headers={"Origin": ORIGIN},
    )
    assert conflict.status_code == 409

    rate = post(
        client,
        "/api/v1/merchandising/pricing/shipping-rates?platform=OZON",
        {
            "route_code": "RU-MOSCOW-ECO",
            "name": "俄罗斯经济线路",
            "base_cost": "75",
            "per_kg_cost": "30",
            "minimum_weight_g": "1",
            "maximum_weight_g": "5000",
            "maximum_length_cm": "60",
            "destination": "RU",
            "enabled": True,
        },
    )
    assert rate.status_code == 201
    assert rate.json()["settings"]["per_kg_cost"] == "30"

    variant_id = product["variants"][0]["id"]
    override = client.put(
        f"/api/v1/merchandising/variants/{variant_id}/pricing-overrides/OZON",
        json={
            "target_margin_rate": "0.30",
            "minimum_profit_cny": "15",
            "manual_sale_price": "899",
            "shipping_rate_id": rate.json()["id"],
        },
        headers={"Origin": ORIGIN},
    )
    assert override.status_code == 200
    assert override.json()["settings"]["manual_sale_price"] == "899"
    assert client.get(
        f"/api/v1/merchandising/variants/{variant_id}/pricing-overrides/OZON"
    ).json()["row_version"] == 1


def test_ozon_category_search_returns_live_read_only_candidates(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.modules.merchandising.router.OzonReadOnlyClient.search_categories",
        lambda self, **kwargs: (
            {
                "category_id": "17028922",
                "category_name": "Органайзеры для хранения",
                "type_id": "17028923",
                "type_name": "Органайзер для хранения",
                "path": ("Дом и сад", "Органайзеры для хранения"),
            },
        ),
    )

    response = client.get(
        "/api/v1/merchandising/ozon/categories",
        params={"query": "органайзер"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "category_id": "17028922",
                "category_name": "Органайзеры для хранения",
                "type_id": "17028923",
                "type_name": "Органайзер для хранения",
                "path": ["Дом и сад", "Органайзеры для хранения"],
            }
        ],
        "total": 1,
        "external_write": False,
    }


def test_product_list_exposes_commercial_production_summary(client: TestClient) -> None:
    created = post(
        client,
        "/api/v1/merchandising/products/self-owned/batch",
        {
            "products": [
                {
                    "product_code": "GX-COMMERCIAL-001",
                    "name": "商用工作台测试商品",
                    "purchase_price": "19.90",
                    "weight_g": "380",
                    "supplier_name": "光序自有供应商",
                    "variants": [
                        {
                            "sku_code": "GX-COMMERCIAL-001-BLUE",
                            "option_values": {"颜色": "蓝色", "尺寸": "M"},
                        }
                    ],
                }
            ]
        },
    )
    assert created.status_code == 201

    response = client.get("/api/v1/merchandising/products")

    assert response.status_code == 200
    product = response.json()["items"][0]
    assert product["production_summary"] == {
        "identity": {
            "thumbnail_url": None,
            "image_state": "MISSING",
            "source_title": "商用工作台测试商品",
            "source_platform": "SELF_OWNED",
            "supplier_name": "光序自有供应商",
            "variant_summary": "蓝色 / M",
        },
        "stage": "MAPPING",
        "stage_label": "类目与属性",
        "blockers": ["PLATFORM_MAPPING_REQUIRED"],
        "next_action": {
            "code": "EDIT_PLATFORM_MAPPING",
            "label": "完善类目与属性",
        },
        "metrics": {
            "sku_count": 1,
            "source_count": 1,
            "backup_source_count": 0,
            "attribute_completion": 0,
            "latest_margin_rate": None,
        },
        "assignee": None,
    }


def test_complete_product_to_listing_package_workflow(client: TestClient) -> None:
    created = post(
        client,
        "/api/v1/merchandising/products",
        {
            "product_code": "GX-ORG-001",
            "name": "旅行收纳袋",
            "brand": "光序",
            "default_language": "zh-CN",
            "variants": [
                {"sku_code": "GX-ORG-001-BLUE", "option_values": {"颜色": "蓝色"}}
            ],
        },
    )
    assert created.status_code == 201
    product = created.json()
    assert product["row_version"] == 1
    assert product["variants"][0]["sku_code"] == "GX-ORG-001-BLUE"

    source = post(
        client,
        f"/api/v1/merchandising/products/{product['id']}/sources",
        {
            "source_type": "1688",
            "external_id": "offer-1688-1",
            "url": "https://detail.1688.com/offer/1.html",
            "supplier_name": "测试供应商",
            "is_primary": True,
            "purchase_price": "18.50",
            "currency": "CNY",
        },
    )
    assert source.status_code == 201
    assert source.json()["is_primary"] is True

    mapping = client.put(
        f"/api/v1/merchandising/products/{product['id']}/platform-mappings/OZON",
        json={
            "category_id": "17028922",
            "type_id": "17028923",
            "attributes": {"85": "Guangxu"},
            "packaging": {"weight_g": 350, "length_mm": 300},
            "compliance": {"adult": False},
        },
        headers={"Origin": ORIGIN},
    )
    assert mapping.status_code == 200
    assert mapping.json()["readiness"]["ready"] is True

    variant_id = product["variants"][0]["id"]
    quote = post(
        client,
        f"/api/v1/merchandising/variants/{variant_id}/pricing-quotes",
        {
            "platform": "OZON",
            "currency": "RUB",
            "exchange_rate": "12.00",
            "platform_fee_rate": "0.15",
            "logistics_cost": "90",
            "target_margin_rate": "0.25",
            "weight_g": "350",
        },
    )
    assert quote.status_code == 201
    assert float(quote.json()["recommended_price"]) > 0
    assert quote.json()["calculation"]["purchase_cost_cny"] == "18.50"

    mismatched_version = post(
        client,
        f"/api/v1/merchandising/products/{product['id']}/listing-packages",
        {
            "platform": "OZON",
            "title": "不会绕过版本校验",
            "description": "不存在或不属于当前商品的冻结内容包必须被阻断。",
            "bullet_points": [],
            "image_urls": ["https://cdn.example.test/placeholder.jpg"],
            "content_package_id": str(uuid4()),
        },
    )
    assert mismatched_version.status_code == 201
    assert mismatched_version.json()["status"] == "BLOCKED"
    assert "CONTENT_PACKAGE_MISMATCH" in mismatched_version.json()["validation"]["blockers"]

    package = post(
        client,
        f"/api/v1/merchandising/products/{product['id']}/listing-packages",
        {
            "platform": "OZON",
            "title": "旅行收纳袋 多规格",
            "description": "适合旅行与家庭整理。",
            "bullet_points": ["轻便", "易收纳"],
            "image_urls": ["https://cdn.example.test/organizer.jpg"],
        },
    )
    assert package.status_code == 201
    body = package.json()
    assert body["status"] == "PENDING_REVIEW"
    assert body["external_write"] is False
    assert len(body["digest"]) == 64
    assert body["validation"]["blockers"] == []

    reviewed = post(
        client,
        f"/api/v1/merchandising/listing-packages/{body['id']}/review",
        {"decision": "APPROVE", "reason": "字段和素材已人工复核"},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "APPROVED"

    frozen = post(
        client,
        f"/api/v1/merchandising/listing-packages/{body['id']}/freeze",
        {},
    )
    assert frozen.status_code == 200
    assert frozen.json()["status"] == "FROZEN"
    assert frozen.json()["external_write"] is False

    detail = client.get(f"/api/v1/merchandising/products/{product['id']}")
    assert detail.status_code == 200
    assert detail.json()["readiness"]["listing_ready"] is True
    assert len(detail.json()["revisions"]) >= 4
    assert detail.json()["platform_mappings"][0]["attributes"]["values"] == {"85": "Guangxu"}
    assert detail.json()["platform_mappings"][0]["packaging"]["weight_g"] == 350
    assert detail.json()["pricing_quotes"][0]["gate"]["passed"] is True
    assert detail.json()["pricing_quotes"][0]["variant_id"] == variant_id

    conflict = client.patch(
        f"/api/v1/merchandising/products/{product['id']}",
        json={"expected_row_version": 99, "name": "冲突更新"},
        headers={"Origin": ORIGIN},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "ROW_VERSION_CONFLICT"


def test_listing_package_blocks_when_dependencies_are_missing(client: TestClient) -> None:
    product = post(
        client,
        "/api/v1/merchandising/products",
        {
            "product_code": "GX-INCOMPLETE",
            "name": "待完善商品",
            "variants": [{"sku_code": "GX-INCOMPLETE-1", "option_values": {}}],
        },
    ).json()
    package = post(
        client,
        f"/api/v1/merchandising/products/{product['id']}/listing-packages",
        {
            "platform": "OZON",
            "title": "",
            "description": "",
            "bullet_points": [],
            "image_urls": [],
        },
    )
    assert package.status_code == 201
    assert package.json()["status"] == "BLOCKED"
    assert set(package.json()["validation"]["blockers"]) >= {
        "PRIMARY_SOURCE_REQUIRED",
        "PLATFORM_MAPPING_REQUIRED",
        "PRICING_QUOTE_REQUIRED",
        "TITLE_REQUIRED",
        "IMAGE_REQUIRED",
    }
    packages = client.get("/api/v1/merchandising/listing-packages")
    assert packages.status_code == 200
    package_view = packages.json()["items"][0]
    assert package_view["payload"]["title"] == ""
    assert package_view["dependency_snapshot"]["product_id"] == product["id"]
    assert package_view["frozen_at"] is None
    assert package_view["created_at"]


def _seed_1688_snapshot(
    client: TestClient,
    *,
    supplier_product_id: str,
    price: str,
    attribute_digest: str,
) -> tuple[UUID, UUID]:
    factory = client.app.state.test_session_factory
    source_id = uuid4()
    snapshot_id = uuid4()
    sku_id = uuid4()
    with factory.begin() as session:
        session.add(
            SourceProduct(
                id=source_id,
                organization_id=INTERNAL_ORGANIZATION_ID,
                account_id=ACCOUNT_ID,
                source_platform="1688",
                supplier_product_id=supplier_product_id,
                canonical_product_url=(
                    f"https://detail.1688.com/offer/{supplier_product_id}.html"
                ),
            )
        )
        session.add(
            CaptureSnapshot(
                id=snapshot_id,
                organization_id=INTERNAL_ORGANIZATION_ID,
                account_id=ACCOUNT_ID,
                source_product_id=source_id,
                semantic_digest=attribute_digest,
                manifest_json={
                    "title_zh": "真实 1688 收纳袋",
                    "images": ["https://img.example.test/1688-storage-main.webp"],
                },
                status=SnapshotStatus.CONFIRMED,
                first_captured_at=datetime.now(UTC),
                confirmed_at=datetime.now(UTC),
            )
        )
        session.add(
            Sku(
                id=sku_id,
                organization_id=INTERNAL_ORGANIZATION_ID,
                account_id=ACCOUNT_ID,
                source_product_id=source_id,
                supplier_sku_id="1688-SKU-BLUE",
                identity_kind=SkuIdentityKind.SUPPLIER_ID,
                identity_value="1688-SKU-BLUE",
                lifecycle_status=SkuLifecycleStatus.ACTIVE,
                last_seen_snapshot_id=snapshot_id,
            )
        )
        session.add(
            SnapshotSku(
                organization_id=INTERNAL_ORGANIZATION_ID,
                account_id=ACCOUNT_ID,
                source_product_id=source_id,
                snapshot_id=snapshot_id,
                sku_id=sku_id,
                supplier_sku_id_observed="1688-SKU-BLUE",
                supplier_sku_name_zh="蓝色",
                attributes_json=[{"name": "颜色", "value": "蓝色"}],
                attributes_digest=attribute_digest,
                price_cny=Decimal(price),
                minimum_order_quantity=Decimal("2"),
            )
        )
    return source_id, snapshot_id


def test_p1_s02_real_lifecycle_gates_and_zero_write(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_id, snapshot_id = _seed_1688_snapshot(
        client,
        supplier_product_id="987654321",
        price="18.50",
        attribute_digest="a" * 64,
    )
    candidates = client.get("/api/v1/merchandising/products/intake-candidates")
    assert candidates.status_code == 200
    assert candidates.json()["items"][0]["source_product_id"] == str(source_id)
    assert candidates.json()["items"][0]["snapshot_id"] == str(snapshot_id)
    assert candidates.json()["items"][0]["title"] == "真实 1688 收纳袋"
    assert candidates.json()["items"][0]["thumbnail_url"].endswith(
        "1688-storage-main.webp"
    )
    assert candidates.json()["items"][0]["claimed"] is False
    claimed = post(
        client,
        "/api/v1/merchandising/products/claim-1688",
        {
            "source_product_id": str(source_id),
            "snapshot_id": str(snapshot_id),
            "product_code": "GX-REAL-1688",
            "name": "真实来源收纳袋",
        },
    )
    assert claimed.status_code == 201
    product = claimed.json()
    assert product["variants"][0]["sku_code"] == "1688-SKU-BLUE"
    assert product["sources"][0]["source_snapshot"]["accepted_snapshot_id"] == str(
        snapshot_id
    )
    candidates = client.get("/api/v1/merchandising/products/intake-candidates")
    assert candidates.json()["items"][0]["claimed"] is True
    assert candidates.json()["items"][0]["claimed_master_product_id"] == product["id"]
    duplicate_claim = post(
        client,
        "/api/v1/merchandising/products/claim-1688",
        {
            "source_product_id": str(source_id),
            "snapshot_id": str(snapshot_id),
            "product_code": "GX-REAL-1688-DUPLICATE",
            "name": "重复认领不应产生 500",
        },
    )
    assert duplicate_claim.status_code == 409
    assert duplicate_claim.json()["code"] == "SOURCE_ALREADY_CLAIMED"

    batch = post(
        client,
        "/api/v1/merchandising/products/self-owned/batch",
        {
            "products": [
                {
                    "product_code": "GX-SELF-001",
                    "name": "自有供应链商品",
                    "purchase_price": "12.80",
                    "weight_g": "420",
                    "variants": [
                        {"sku_code": "GX-SELF-001-A", "option_values": {"规格": "A"}}
                    ],
                }
            ]
        },
    )
    assert batch.status_code == 201
    assert batch.json()["total"] == 1
    assert batch.json()["items"][0]["sources"][0]["source_type"] == "SELF_OWNED"

    backup = post(
        client,
        f"/api/v1/merchandising/products/{product['id']}/sources",
        {
            "source_type": "1688",
            "external_id": "backup-offer",
            "is_primary": False,
            "priority": 2,
            "purchase_price": "19.20",
        },
    )
    assert backup.status_code == 201
    detail = client.get(f"/api/v1/merchandising/products/{product['id']}").json()
    assert len(detail["sources"]) == 2
    assert sum(1 for value in detail["sources"] if value["is_primary"]) == 1

    blocked_mapping = client.put(
        f"/api/v1/merchandising/products/{product['id']}/platform-mappings/OZON",
        json={
            "category_id": "17028922",
            "type_id": "17028923",
            "attributes": {"85": "Guangxu"},
            "required_attribute_ids": ["85", "4191"],
        },
        headers={"Origin": ORIGIN},
    )
    assert blocked_mapping.status_code == 200
    assert blocked_mapping.json()["readiness"]["ready"] is False
    assert blocked_mapping.json()["readiness"]["missing_required_attribute_ids"] == [
        "4191"
    ]

    ready_mapping = client.put(
        f"/api/v1/merchandising/products/{product['id']}/platform-mappings/OZON",
        json={
            "category_id": "17028922",
            "type_id": "17028923",
            "attributes": {"85": "Guangxu", "4191": "旅行收纳"},
            "required_attribute_ids": ["85", "4191"],
        },
        headers={"Origin": ORIGIN},
    )
    assert ready_mapping.json()["readiness"]["ready"] is True

    variant_id = product["variants"][0]["id"]
    low = post(
        client,
        f"/api/v1/merchandising/variants/{variant_id}/pricing-quotes",
        {
            "platform": "OZON",
            "currency": "RUB",
            "exchange_rate": "12",
            "platform_fee_rate": "0.15",
            "logistics_cost": "90",
            "target_margin_rate": "0.25",
            "minimum_margin_rate": "0.20",
            "sale_price": "350",
            "weight_g": "350",
            "domestic_shipping_cost": "3",
            "packaging_cost": "1.5",
        },
    )
    assert low.status_code == 201
    assert low.json()["gate"]["passed"] is False
    assert low.json()["gate"]["blockers"] == ["LOW_MARGIN_BLOCKED"]

    profitable = post(
        client,
        f"/api/v1/merchandising/variants/{variant_id}/pricing-quotes",
        {
            "platform": "OZON",
            "currency": "RUB",
            "exchange_rate": "12",
            "platform_fee_rate": "0.15",
            "logistics_cost": "90",
            "target_margin_rate": "0.25",
            "minimum_margin_rate": "0.20",
            "sale_price": "900",
            "weight_g": "350",
            "domestic_shipping_cost": "3",
            "packaging_cost": "1.5",
        },
    )
    assert profitable.json()["gate"]["passed"] is True
    assert profitable.json()["calculation"]["weight_g"] == "350"

    package = post(
        client,
        f"/api/v1/merchandising/products/{product['id']}/listing-packages",
        {
            "platform": "OZON",
            "title": "Органайзер для путешествий",
            "description": "Прочный органайзер для хранения вещей.",
            "bullet_points": ["Легкий", "Удобный"],
            "image_urls": ["https://cdn.example.test/organizer.png"],
            "content_provider": "AI_ASSISTED",
        },
    )
    assert package.status_code == 201
    assert package.json()["status"] == "PENDING_REVIEW"
    reviewed = post(
        client,
        f"/api/v1/merchandising/listing-packages/{package.json()['id']}/review",
        {"decision": "APPROVE", "reason": "人工核对俄语文案、属性、价格和图片"},
    )
    assert reviewed.json()["status"] == "APPROVED"
    frozen = post(
        client,
        f"/api/v1/merchandising/listing-packages/{package.json()['id']}/freeze",
        {},
    )
    assert frozen.json()["status"] == "FROZEN"

    monkeypatch.setattr(
        "app.modules.merchandising.router.OzonReadOnlyClient.validate_target",
        lambda self, **kwargs: OzonTargetSnapshot(
            store_reference=kwargs["store_reference"],
            seller_id="4835499",
            seller_name="test-seller",
            warehouse_count=1,
            description_category_id=kwargs["description_category_id"],
            type_id=kwargs["type_id"],
            category_name="Органайзеры",
        ),
    )
    dry_run = post(
        client,
        f"/api/v1/merchandising/listing-packages/{package.json()['id']}/ozon-dry-run",
        {"store_reference": "ozon-test"},
    )
    assert dry_run.status_code == 200
    assert dry_run.json()["status"] == "READY"
    assert dry_run.json()["external_write"] is False
    assert dry_run.json()["write_endpoint_calls"] == 0
    assert all(value["passed"] for value in dry_run.json()["field_results"])

    factory = client.app.state.test_session_factory
    changed_snapshot_id = uuid4()
    with factory.begin() as session:
        source_sku = session.scalar(
            select(Sku).where(Sku.source_product_id == source_id)
        )
        assert source_sku is not None
        session.add(
            CaptureSnapshot(
                id=changed_snapshot_id,
                organization_id=INTERNAL_ORGANIZATION_ID,
                account_id=ACCOUNT_ID,
                source_product_id=source_id,
                semantic_digest="b" * 64,
                manifest_json={"title_zh": "真实 1688 收纳袋价格变化"},
                status=SnapshotStatus.CONFIRMED,
                first_captured_at=datetime.now(UTC),
                confirmed_at=datetime.now(UTC),
            )
        )
        session.add(
            SnapshotSku(
                organization_id=INTERNAL_ORGANIZATION_ID,
                account_id=ACCOUNT_ID,
                source_product_id=source_id,
                snapshot_id=changed_snapshot_id,
                sku_id=source_sku.id,
                supplier_sku_id_observed="1688-SKU-BLUE",
                supplier_sku_name_zh="蓝色",
                attributes_json=[{"name": "颜色", "value": "蓝色"}],
                attributes_digest="b" * 64,
                price_cny=Decimal("22.80"),
                minimum_order_quantity=Decimal("2"),
            )
        )
    primary_source_id = next(
        value["id"] for value in product["sources"] if value["is_primary"]
    )
    refreshed = post(
        client,
        (
            f"/api/v1/merchandising/products/{product['id']}/sources/"
            f"{primary_source_id}/refresh"
        ),
        {"snapshot_id": str(changed_snapshot_id)},
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["master_overwritten"] is False
    assert refreshed.json()["differences"][0]["change_type"] == "CHANGED"
    packages = client.get("/api/v1/merchandising/listing-packages").json()["items"]
    assert next(value for value in packages if value["id"] == package.json()["id"])[
        "status"
    ] == "STALE"
    unchanged = client.get(
        f"/api/v1/merchandising/products/{product['id']}"
    ).json()
    assert unchanged["name"] == product["name"]

    conflict = client.patch(
        f"/api/v1/merchandising/products/{product['id']}",
        json={"expected_row_version": 999, "name": "并发覆盖"},
        headers={"Origin": ORIGIN},
    )
    assert conflict.status_code == 409

    client.app.dependency_overrides[require_tenant_context] = lambda: TenantContext(
        account_id=ACCOUNT_ID,
        organization_id=UUID("00000000-0000-0000-0000-000000009999"),
        business_space_id=INTERNAL_BUSINESS_SPACE_ID,
        capabilities=frozenset({"product:read", "sku:configure"}),
    )
    isolated = client.get(f"/api/v1/merchandising/products/{product['id']}")
    assert isolated.status_code == 404

    client.app.dependency_overrides[require_tenant_context] = lambda: TenantContext(
        account_id=ACCOUNT_ID,
        organization_id=INTERNAL_ORGANIZATION_ID,
        business_space_id=INTERNAL_BUSINESS_SPACE_ID,
        capabilities=frozenset({"product:read"}),
    )
    denied = post(
        client,
        "/api/v1/merchandising/products/self-owned/batch",
        {
            "products": [
                {
                    "product_code": "DENIED",
                    "name": "无权限写入",
                    "purchase_price": "1",
                    "variants": [{"sku_code": "DENIED-1", "option_values": {}}],
                }
            ]
        },
    )
    assert denied.status_code == 403
