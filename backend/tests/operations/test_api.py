from collections.abc import Iterator
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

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
from app.modules.operations.models import PlatformProduct, PlatformSyncRun
from app.modules.tenancy.constants import (
    INTERNAL_BUSINESS_SPACE_ID,
    INTERNAL_ORGANIZATION_ID,
)
from tests.tenancy.helpers import install_tenant_override

ORIGIN = "http://127.0.0.1:5173"
ACCOUNT_ID = UUID(int=801)
STORE_ID = UUID(int=802)


@pytest.fixture()
def operations_api_client(test_settings) -> Iterator[TestClient]:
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
                email_normalized="operations-owner@example.test",
                password_hash="hash",
            )
        )
        run = PlatformSyncRun(
            id=UUID(int=803),
            organization_id=INTERNAL_ORGANIZATION_ID,
            business_space_id=INTERNAL_BUSINESS_SPACE_ID,
            store_id=STORE_ID,
            platform_code="OZON",
            resource_type="OZON_CATALOG",
            mode="READ_ONLY",
            status="SUCCEEDED",
            idempotency_key="seed-catalog",
            items_received=1,
            items_upserted=1,
            requested_by_account_id=ACCOUNT_ID,
            started_at=datetime(2026, 7, 31, tzinfo=UTC),
            completed_at=datetime(2026, 7, 31, tzinfo=UTC),
        )
        session.add(run)
        session.add(
            PlatformProduct(
                organization_id=INTERNAL_ORGANIZATION_ID,
                business_space_id=INTERNAL_BUSINESS_SPACE_ID,
                store_id=STORE_ID,
                platform_code="OZON",
                external_product_id="101",
                external_offer_id="offer-101",
                name="Organizer",
                description_category_id="17028922",
                type_id="17028923",
                visibility="VISIBLE",
                is_archived=False,
                moderation_status="approved",
                moderation_message=None,
                barcodes_json=["4600000000101"],
                attributes_json=[{"id": 85, "values": [{"value": "Guangxu"}]}],
                media_json=["https://cdn.example/101.jpg"],
                observed_at=datetime(2026, 7, 31, tzinfo=UTC),
                last_sync_run_id=run.id,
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
        email_normalized="operations-owner@example.test",
        roles=frozenset({"owner"}),
        capabilities=frozenset({"product:read", "import:create"}),
    )
    application.dependency_overrides[get_current_principal] = lambda: principal
    install_tenant_override(application, lambda: principal)
    try:
        yield TestClient(application, raise_server_exceptions=True)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_platform_products_api_returns_normalized_catalog_without_raw_payload(
    operations_api_client: TestClient,
) -> None:
    response = operations_api_client.get("/api/v1/operations/products")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0] == {
        "id": body["items"][0]["id"],
        "store_id": str(STORE_ID),
        "platform_code": "OZON",
        "external_product_id": "101",
        "external_offer_id": "offer-101",
        "name": "Organizer",
        "description_category_id": "17028922",
        "type_id": "17028923",
        "visibility": "VISIBLE",
        "is_archived": False,
        "moderation_status": "approved",
        "moderation_message": None,
        "barcodes": ["4600000000101"],
        "attributes": [{"id": 85, "values": [{"value": "Guangxu"}]}],
        "media_urls": ["https://cdn.example/101.jpg"],
        "observed_at": body["items"][0]["observed_at"],
    }
    assert body["items"][0]["observed_at"].startswith("2026-07-31T00:00:00")
    assert "payload" not in response.text


def test_catalog_sync_api_fails_closed_when_provider_is_disabled(
    operations_api_client: TestClient,
) -> None:
    response = operations_api_client.post(
        "/api/v1/operations/ozon/catalog-sync",
        headers={"Origin": ORIGIN, "Idempotency-Key": "catalog-sync-disabled"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "OZON_READ_DISABLED"


def test_commerce_api_returns_normalized_read_only_groups(
    operations_api_client: TestClient,
) -> None:
    response = operations_api_client.get("/api/v1/operations/commerce")

    assert response.status_code == 200
    assert response.json() == {
        "prices": [],
        "inventory": [],
        "warehouses": [],
        "promotions": [],
    }
    assert "payload" not in response.text


def test_commerce_sync_api_fails_closed_when_provider_is_disabled(
    operations_api_client: TestClient,
) -> None:
    response = operations_api_client.post(
        "/api/v1/operations/ozon/commerce-sync",
        headers={"Origin": ORIGIN, "Idempotency-Key": "commerce-sync-disabled"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "OZON_READ_DISABLED"


def test_fulfillment_api_returns_normalized_read_only_groups(
    operations_api_client: TestClient,
) -> None:
    response = operations_api_client.get("/api/v1/operations/fulfillment")

    assert response.status_code == 200
    assert response.json() == {"orders": [], "returns": []}
    assert "payload" not in response.text


def test_fulfillment_sync_api_fails_closed_when_provider_is_disabled(
    operations_api_client: TestClient,
) -> None:
    response = operations_api_client.post(
        "/api/v1/operations/ozon/fulfillment-sync",
        headers={"Origin": ORIGIN, "Idempotency-Key": "fulfillment-disabled"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "OZON_READ_DISABLED"


def test_finance_api_distinguishes_platform_net_from_final_profit(
    operations_api_client: TestClient,
) -> None:
    response = operations_api_client.get("/api/v1/operations/finance")
    assert response.status_code == 200
    assert response.json() == {
        "transactions": [],
        "gross_sales": "0",
        "commission_total": "0",
        "platform_net_result": "0",
        "transaction_count": 0,
        "latest_observed_at": None,
    }
