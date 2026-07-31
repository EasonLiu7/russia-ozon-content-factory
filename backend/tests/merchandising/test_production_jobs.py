from __future__ import annotations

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
from app.modules.tenancy.dependencies import require_tenant_context
from tests.tenancy.helpers import install_tenant_override

ORIGIN = "http://127.0.0.1:5173"
ACCOUNT_ID = UUID(int=9201)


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
        session.add(Account(id=ACCOUNT_ID, email_normalized="jobs@example.test", password_hash="hash"))
    app = create_app(
        settings=test_settings,
        container=AppContainer(settings=test_settings, session_factory=factory, redis_client=cast(object, object())),
    )
    principal = AuthenticatedPrincipal(
        account_id=ACCOUNT_ID,
        email_normalized="jobs@example.test",
        roles=frozenset({"owner"}),
        capabilities=frozenset({"product:read", "sku:configure"}),
    )
    app.dependency_overrides[get_current_principal] = lambda: principal
    install_tenant_override(app, lambda: principal)
    try:
        yield TestClient(app)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def create_product(client: TestClient, code: str) -> str:
    response = client.post(
        "/api/v1/merchandising/products/self-owned/batch",
        headers={"Origin": ORIGIN},
        json={
            "products": [{
                "product_code": code,
                "name": f"商品 {code}",
                "purchase_price": "10.00",
                "weight_g": "200",
                "variants": [{"sku_code": f"{code}-01", "option_values": {}}],
            }],
        },
    )
    assert response.status_code == 201
    return response.json()["items"][0]["id"]


def test_batch_job_is_idempotent_and_returns_item_results(client: TestClient) -> None:
    product_id = create_product(client, "GX-JOB-001")
    payload = {
        "action": "ASSIGN_OWNER",
        "product_ids": [product_id],
        "parameters": {"assignee_account_id": str(ACCOUNT_ID)},
    }
    headers = {"Origin": ORIGIN, "Idempotency-Key": "assign-owner-001"}

    first = client.post("/api/v1/merchandising/production/jobs", headers=headers, json=payload)
    repeated = client.post("/api/v1/merchandising/production/jobs", headers=headers, json=payload)

    assert first.status_code == 201
    assert repeated.status_code == 201
    assert repeated.json() == first.json()
    assert first.json()["status"] == "COMPLETED"
    assert first.json()["summary"] == {"total": 1, "succeeded": 1, "failed": 0}
    assert first.json()["items"][0]["status"] == "SUCCEEDED"

    changed = client.post(
        "/api/v1/merchandising/production/jobs",
        headers=headers,
        json={**payload, "parameters": {"assignee_account_id": str(UUID(int=9999))}},
    )
    assert changed.status_code == 409
    assert changed.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_unavailable_executor_and_unknown_product_never_report_fake_success(client: TestClient) -> None:
    product_id = create_product(client, "GX-JOB-002")
    unknown_id = str(UUID(int=880088))

    response = client.post(
        "/api/v1/merchandising/production/jobs",
        headers={"Origin": ORIGIN, "Idempotency-Key": "content-batch-001"},
        json={
            "action": "GENERATE_CONTENT",
            "product_ids": [product_id, unknown_id],
            "parameters": {},
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "COMPLETED_WITH_ERRORS"
    assert body["summary"] == {"total": 2, "succeeded": 0, "failed": 2}
    assert [(item["status"], item["code"]) for item in body["items"]] == [
        ("NOT_EXECUTABLE", "EXECUTOR_NOT_AVAILABLE"),
        ("FAILED", "PRODUCT_NOT_FOUND"),
    ]
