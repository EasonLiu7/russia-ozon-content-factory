from __future__ import annotations

from collections.abc import Iterator
from typing import cast
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.container import AppContainer
from app.core.database import Base
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.model_registry import register_models
from app.modules.accounts.models import Account
from app.modules.accounts.router import get_current_principal
from app.modules.catalog.types import SnapshotStatus
from tests.production.fixtures import (
    make_product,
    make_sku,
    make_snapshot,
    make_snapshot_sku,
)
from tests.tenancy.helpers import install_tenant_override


ORIGIN = "http://127.0.0.1:5173"
OWNER_ID = UUID(int=101)
OTHER_ACCOUNT_ID = UUID(int=102)
PRODUCT_ID = UUID(int=201)
OTHER_PRODUCT_ID = UUID(int=202)
SKU_ID = UUID(int=301)
OTHER_SKU_ID = UUID(int=302)
SNAPSHOT_ID = UUID(int=401)
OTHER_SNAPSHOT_ID = UUID(int=402)
QUANTITY_FIELDS = (
    "main",
    "scene",
    "benefit",
    "dimension",
    "usage",
    "package",
    "comparison",
)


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
    _seed_database(factory)
    application = create_app(
        settings=test_settings,
        container=AppContainer(
            settings=test_settings,
            session_factory=factory,
            redis_client=cast(object, object()),
        ),
    )
    application.state.test_principal = _principal(OWNER_ID, {"product:read", "sku:configure"})
    application.dependency_overrides[get_current_principal] = (
        lambda: application.state.test_principal
    )
    install_tenant_override(application, lambda: application.state.test_principal)
    try:
        yield TestClient(application, raise_server_exceptions=True)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_get_product_skus_returns_minimal_current_configuration(api_client: TestClient) -> None:
    response = api_client.get(f"/api/v1/products/{PRODUCT_ID}/skus")

    assert response.status_code == 200
    payload = response.json()
    assert payload["product_id"] == str(PRODUCT_ID)
    assert payload["skus"] == [
        {
            "sku_id": str(SKU_ID),
            "supplier_sku_id": f"supplier-{SKU_ID.int}",
            "supplier_sku_name_zh": f"SKU {SKU_ID.int}",
            "attributes": [{"name_zh": "颜色", "value_zh": "红色"}],
            "lifecycle_status": "ACTIVE",
            "identity_needs_review": False,
            "has_confirmed_snapshot": True,
            "version": 0,
            "selection_status": "PENDING",
            "quantities": _quantities(),
            "insufficient_reason": None,
            "requires_revalidation": False,
            "blockers": [],
            "dimension_evidence_status": "NOT_REQUIRED",
        }
    ]
    serialized = response.text
    for forbidden in ("manifest", "object_key", "request_digest", str(OTHER_ACCOUNT_ID)):
        assert forbidden not in serialized


def test_get_product_skus_requires_authentication(api_client: TestClient) -> None:
    api_client.app.dependency_overrides.pop(get_current_principal)

    response = api_client.get(f"/api/v1/products/{PRODUCT_ID}/skus")

    assert response.status_code == 401


def test_get_product_skus_requires_product_read_capability(api_client: TestClient) -> None:
    api_client.app.state.test_principal = _principal(OWNER_ID, {"sku:configure"})

    response = api_client.get(f"/api/v1/products/{PRODUCT_ID}/skus")

    assert response.status_code == 403
    assert response.json()["code"] == "CAPABILITY_REQUIRED"


def test_get_product_skus_hides_cross_account_and_missing_products(api_client: TestClient) -> None:
    cross_account = api_client.get(f"/api/v1/products/{OTHER_PRODUCT_ID}/skus")
    missing = api_client.get("/api/v1/products/00000000-0000-0000-0000-000000000999/skus")

    assert cross_account.status_code == missing.status_code == 404
    assert cross_account.json() == missing.json()


def test_patch_production_config_rejects_missing_or_invalid_idempotency_key(
    api_client: TestClient,
) -> None:
    body = _configure_request()
    missing = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN},
        json=body,
    )
    invalid = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "invalid key"},
        json=body,
    )

    assert missing.status_code == invalid.status_code == 422


def test_patch_production_config_creates_config_and_returns_version_one(
    api_client: TestClient,
) -> None:
    response = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "configure-one"},
        json=_configure_request(),
    )

    assert response.status_code == 200
    assert response.json() == {
        "version": 1,
        "selection_status": "SELECTED",
        "quantities": _quantities(main=1),
        "insufficient_reason": None,
        "requires_revalidation": False,
        "blockers": [],
        "dimension_evidence_status": "NOT_REQUIRED",
        "quantities_cleared": False,
    }
    serialized = response.text
    for forbidden in ("manifest", "object_key", "request_digest", str(OTHER_ACCOUNT_ID)):
        assert forbidden not in serialized


@pytest.mark.parametrize("field", QUANTITY_FIELDS)
@pytest.mark.parametrize("invalid_value", [True, "1", 1.0])
def test_patch_rejects_non_strict_quantity_types(
    api_client: TestClient,
    field: str,
    invalid_value: object,
) -> None:
    body = _configure_request()
    quantities = dict(_quantities(main=1))
    quantities[field] = invalid_value
    body["quantities"] = quantities

    response = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": f"strict-quantity-{field}"},
        json=body,
    )

    _assert_request_validation_error(response)


@pytest.mark.parametrize("invalid_value", [True, "1", 1.0])
@pytest.mark.parametrize("batch", [False, True])
def test_single_and_batch_reject_non_strict_expected_version(
    api_client: TestClient,
    invalid_value: object,
    batch: bool,
) -> None:
    body = _configure_request()
    body["expected_version"] = invalid_value
    if batch:
        body["sku_id"] = str(SKU_ID)
        response = api_client.post(
            "/api/v1/skus/batch-production-config",
            headers={"Origin": ORIGIN, "Idempotency-Key": "strict-batch-version"},
            json={"items": [body]},
        )
    else:
        response = api_client.patch(
            f"/api/v1/skus/{SKU_ID}/production-config",
            headers={"Origin": ORIGIN, "Idempotency-Key": "strict-single-version"},
            json=body,
        )

    _assert_request_validation_error(response)


@pytest.mark.parametrize("field", QUANTITY_FIELDS)
@pytest.mark.parametrize("invalid_value", [True, "1", 1.0])
def test_batch_rejects_non_strict_quantity_types(
    api_client: TestClient,
    field: str,
    invalid_value: object,
) -> None:
    body = _configure_request()
    quantities = dict(_quantities(main=1))
    quantities[field] = invalid_value
    body["quantities"] = quantities
    body["sku_id"] = str(SKU_ID)

    response = api_client.post(
        "/api/v1/skus/batch-production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": f"strict-batch-quantity-{field}"},
        json={"items": [body]},
    )

    _assert_request_validation_error(response)


def test_insufficient_reason_is_normalized_and_returned_by_patch_replay_and_get(
    api_client: TestClient,
) -> None:
    body = {
        **_configure_request(),
        "selection_status": "INSUFFICIENT_DATA",
        "quantities": _quantities(),
        "insufficient_reason": "  missing dimensions  ",
    }
    headers = {"Origin": ORIGIN, "Idempotency-Key": "insufficient-reason"}

    first = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers=headers,
        json=body,
    )
    replay = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers=headers,
        json=body,
    )
    current = api_client.get(f"/api/v1/products/{PRODUCT_ID}/skus")

    assert first.status_code == replay.status_code == current.status_code == 200
    assert first.json()["insufficient_reason"] == "missing dimensions"
    assert replay.json()["insufficient_reason"] == "missing dimensions"
    assert current.json()["skus"][0]["insufficient_reason"] == "missing dimensions"


def test_insufficient_reason_is_trimmed_before_max_length_validation(
    api_client: TestClient,
) -> None:
    rejected = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "reason-five-oh-one"},
        json={
            **_configure_request(),
            "selection_status": "INSUFFICIENT_DATA",
            "quantities": _quantities(),
            "insufficient_reason": f"  {'x' * 501}  ",
        },
    )
    accepted = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "reason-five-hundred"},
        json={
            **_configure_request(),
            "selection_status": "INSUFFICIENT_DATA",
            "quantities": _quantities(),
            "insufficient_reason": f"  {'x' * 500}  ",
        },
    )

    assert accepted.status_code == 200
    assert accepted.json()["insufficient_reason"] == "x" * 500
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "SKU_CONFIG_SELECTION_INVALID"


def test_patch_production_config_maps_total_above_thirty_to_422(
    api_client: TestClient,
) -> None:
    body = _configure_request()
    body["quantities"] = {
        "main": 10,
        "scene": 10,
        "benefit": 10,
        "dimension": 0,
        "usage": 1,
        "package": 0,
        "comparison": 0,
    }

    response = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "configure-total-limit"},
        json=body,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "SKU_CONFIG_TOTAL_LIMIT_EXCEEDED"


def test_patch_production_config_returns_current_version_on_conflict(
    api_client: TestClient,
) -> None:
    first = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "configure-first"},
        json=_configure_request(),
    )
    assert first.status_code == 200

    conflict = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "configure-stale"},
        json=_configure_request(),
    )

    assert conflict.status_code == 409
    assert conflict.json() == {
        "code": "SKU_CONFIG_VERSION_CONFLICT",
        "message": "SKU 制作配置版本已变化",
        "current_version": 1,
    }


def test_patch_production_config_requires_sku_configure_capability(api_client: TestClient) -> None:
    api_client.app.state.test_principal = _principal(OWNER_ID, {"product:read"})

    response = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "configure-denied"},
        json=_configure_request(),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "CAPABILITY_REQUIRED"


def test_patch_production_config_hides_cross_account_and_missing_skus(api_client: TestClient) -> None:
    cross_account = api_client.patch(
        f"/api/v1/skus/{OTHER_SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "configure-cross-account"},
        json=_configure_request(),
    )
    missing = api_client.patch(
        "/api/v1/skus/00000000-0000-0000-0000-000000000998/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "configure-missing"},
        json=_configure_request(),
    )

    assert cross_account.status_code == missing.status_code == 404
    assert cross_account.json() == missing.json()


def test_patch_production_config_keeps_origin_gate(api_client: TestClient) -> None:
    response = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Idempotency-Key": "configure-no-origin"},
        json=_configure_request(),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "ORIGIN_REJECTED"


def test_patch_request_rejects_unknown_fields_and_incomplete_quantities(api_client: TestClient) -> None:
    unknown_field = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "configure-extra"},
        json={**_configure_request(), "unexpected": True},
    )
    incomplete_quantities = api_client.patch(
        f"/api/v1/skus/{SKU_ID}/production-config",
        headers={"Origin": ORIGIN, "Idempotency-Key": "configure-incomplete"},
        json={
            **_configure_request(),
            "quantities": {"main": 1},
        },
    )

    assert unknown_field.status_code == incomplete_quantities.status_code == 422


def _principal(account_id: UUID, capabilities: set[str]) -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        account_id=account_id,
        email_normalized=f"account-{account_id.int}@example.test",
        roles=frozenset({"operator"}),
        capabilities=frozenset(capabilities),
    )


def _seed_database(factory: sessionmaker[Session]) -> None:
    with factory.begin() as session:
        session.add_all(
            [
                Account(id=OWNER_ID, email_normalized="owner@example.test", password_hash="hash"),
                Account(
                    id=OTHER_ACCOUNT_ID,
                    email_normalized="other@example.test",
                    password_hash="hash",
                ),
                make_product(
                    account_id=OWNER_ID,
                    product_id=PRODUCT_ID,
                    supplier_product_id="owner-product",
                ),
                make_product(
                    account_id=OTHER_ACCOUNT_ID,
                    product_id=OTHER_PRODUCT_ID,
                    supplier_product_id="other-product",
                ),
                make_snapshot(
                    account_id=OWNER_ID,
                    product_id=PRODUCT_ID,
                    snapshot_id=SNAPSHOT_ID,
                    digest="a" * 64,
                    status=SnapshotStatus.CONFIRMED,
                ),
                make_snapshot(
                    account_id=OTHER_ACCOUNT_ID,
                    product_id=OTHER_PRODUCT_ID,
                    snapshot_id=OTHER_SNAPSHOT_ID,
                    digest="b" * 64,
                    status=SnapshotStatus.CONFIRMED,
                ),
                make_sku(
                    account_id=OWNER_ID,
                    product_id=PRODUCT_ID,
                    sku_id=SKU_ID,
                    last_seen_snapshot_id=SNAPSHOT_ID,
                ),
                make_sku(
                    account_id=OTHER_ACCOUNT_ID,
                    product_id=OTHER_PRODUCT_ID,
                    sku_id=OTHER_SKU_ID,
                    last_seen_snapshot_id=OTHER_SNAPSHOT_ID,
                ),
                make_snapshot_sku(
                    account_id=OWNER_ID,
                    product_id=PRODUCT_ID,
                    snapshot_id=SNAPSHOT_ID,
                    snapshot_sku_id=uuid4(),
                    sku_id=SKU_ID,
                    attributes_json=[{"name_zh": "颜色", "value_zh": "红色"}],
                ),
                make_snapshot_sku(
                    account_id=OTHER_ACCOUNT_ID,
                    product_id=OTHER_PRODUCT_ID,
                    snapshot_id=OTHER_SNAPSHOT_ID,
                    snapshot_sku_id=uuid4(),
                    sku_id=OTHER_SKU_ID,
                    attributes_json=[{"name_zh": "颜色", "value_zh": "蓝色"}],
                ),
            ]
        )


def _quantities(*, main: int = 0) -> dict[str, int]:
    return {
        "main": main,
        "scene": 0,
        "benefit": 0,
        "dimension": 0,
        "usage": 0,
        "package": 0,
        "comparison": 0,
    }


def _configure_request() -> dict[str, object]:
    return {
        "expected_version": 0,
        "selection_status": "SELECTED",
        "quantities": _quantities(main=1),
        "insufficient_reason": None,
    }


def _assert_request_validation_error(response: object) -> None:
    assert getattr(response, "status_code") == 422
    payload = response.json()
    assert set(payload) == {"detail"}
    serialized = response.text
    assert "SKU_CONFIG_" not in serialized
    assert "_PRODUCTION_" not in serialized
