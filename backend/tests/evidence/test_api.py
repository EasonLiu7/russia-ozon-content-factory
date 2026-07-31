from __future__ import annotations

from collections.abc import Iterator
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
from tests.production.fixtures import make_product
from tests.tenancy.helpers import install_tenant_override


ORIGIN = "http://127.0.0.1:5173"
ACCOUNT_ID = UUID(int=101)
PRODUCT_ID = UUID(int=201)


@pytest.fixture()
def api_client(test_settings) -> Iterator[TestClient]:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory.begin() as session:
        session.add_all(
            [
                Account(
                    id=ACCOUNT_ID,
                    email_normalized="owner@example.test",
                    password_hash="hash",
                ),
                make_product(
                    account_id=ACCOUNT_ID,
                    product_id=PRODUCT_ID,
                    supplier_product_id="owner-product",
                ),
            ]
        )
    application = create_app(
        settings=test_settings,
        container=AppContainer(
            settings=test_settings,
            session_factory=factory,
            redis_client=cast(object, object()),
        ),
    )
    application.state.test_principal = _principal(
        {"product:read", "content:edit", "content:approve", "version:freeze"}
    )
    application.dependency_overrides[get_current_principal] = (
        lambda: application.state.test_principal
    )
    install_tenant_override(application, lambda: application.state.test_principal)
    try:
        yield TestClient(application, raise_server_exceptions=True)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_fact_api_supports_create_confirm_list_and_freeze(api_client: TestClient) -> None:
    created = api_client.post(
        f"/api/v1/products/{PRODUCT_ID}/facts",
        headers={"Origin": ORIGIN, "Idempotency-Key": "fact-material"},
        json={
            "fact_key": "material",
            "value": "不锈钢",
            "normalized_value": "不锈钢",
            "unit": None,
            "language": "zh-CN",
            "scope": "PRODUCT",
            "sku_id": None,
            "source_kind": "SNAPSHOT_FIELD",
            "source_ref": "snapshot:20#attributes.material",
            "confidence": 0.95,
            "high_risk": True,
        },
    )
    assert created.status_code == 201
    fact_id = created.json()["id"]

    confirmed = api_client.post(
        f"/api/v1/products/{PRODUCT_ID}/facts/{fact_id}/decisions",
        headers={"Origin": ORIGIN},
        json={
            "action": "CONFIRM",
            "expected_version": 1,
            "reason": "供应商参数页明确标注",
        },
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "CONFIRMED"

    listed = api_client.get(f"/api/v1/products/{PRODUCT_ID}/facts")
    assert listed.status_code == 200
    assert listed.json()["summary"] == {
        "total": 1,
        "pending": 0,
        "confirmed": 1,
        "rejected": 0,
        "conflicts": 0,
    }

    frozen = api_client.post(
        f"/api/v1/products/{PRODUCT_ID}/fact-packages",
        headers={"Origin": ORIGIN, "Idempotency-Key": "package-v1"},
    )
    assert frozen.status_code == 201
    assert frozen.json()["version"] == 1
    assert frozen.json()["fact_count"] == 1

    packages = api_client.get(f"/api/v1/products/{PRODUCT_ID}/fact-packages")
    assert packages.status_code == 200
    assert packages.json()[0]["id"] == frozen.json()["id"]
    assert packages.json()[0]["fact_count"] == 1


def test_fact_api_enforces_capabilities_and_hides_missing_product(
    api_client: TestClient,
) -> None:
    api_client.app.state.test_principal = _principal({"product:read"})
    denied = api_client.post(
        f"/api/v1/products/{PRODUCT_ID}/facts",
        headers={"Origin": ORIGIN, "Idempotency-Key": "denied"},
        json={
            "fact_key": "material",
            "value": "钢",
            "normalized_value": "钢",
            "language": "zh-CN",
            "scope": "PRODUCT",
            "source_kind": "MANUAL",
            "source_ref": "manual:operator",
            "confidence": 1,
            "high_risk": False,
        },
    )
    missing = api_client.get(
        "/api/v1/products/00000000-0000-0000-0000-000000000999/facts"
    )

    assert denied.status_code == 403
    assert denied.json()["code"] == "CAPABILITY_REQUIRED"
    assert missing.status_code == 404
    assert missing.json()["code"] == "FACT_PRODUCT_NOT_FOUND"


def _principal(capabilities: set[str]) -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        account_id=ACCOUNT_ID,
        email_normalized="owner@example.test",
        roles=frozenset({"operator"}),
        capabilities=frozenset(capabilities),
    )
