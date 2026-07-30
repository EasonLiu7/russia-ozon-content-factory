from collections.abc import Iterator
from typing import cast
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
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
    try:
        yield TestClient(app)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def post(client: TestClient, path: str, payload: dict[str, object]):
    return client.post(path, json=payload, headers={"Origin": ORIGIN})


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
        },
    )
    assert quote.status_code == 201
    assert float(quote.json()["recommended_price"]) > 0
    assert quote.json()["calculation"]["purchase_cost_cny"] == "18.50"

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
    assert body["status"] == "READY"
    assert body["external_write"] is False
    assert len(body["digest"]) == 64
    assert body["validation"]["blockers"] == []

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
