from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.modules.catalog.models import CaptureSnapshot, Sku, SnapshotSku, SourceProduct
from app.modules.catalog.types import SkuIdentityKind, SkuLifecycleStatus, SnapshotStatus
from app.modules.merchandising.models import MasterProduct, MasterVariant, ProductSource
from app.modules.selection.models import CandidateProduct, SelectionResult
from app.modules.tenancy.service import TenantContext
from tests.selection.conftest import (
    ACCOUNT_ID,
    BUSINESS_SPACE_ID,
    ORGANIZATION_ID,
    ORIGIN,
    OTHER_BUSINESS_SPACE_ID,
    OTHER_ORGANIZATION_ID,
)


def _post(
    client: TestClient,
    path: str,
    payload: dict[str, object] | None = None,
    *,
    idempotency_key: str | None = None,
):
    headers = {"Origin": ORIGIN}
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return client.post(path, json=payload, headers=headers)


def _patch(client: TestClient, path: str, payload: dict[str, object]):
    return client.patch(path, json=payload, headers={"Origin": ORIGIN})


def _create_project(
    client: TestClient, project_payload: dict[str, object]
) -> dict[str, object]:
    response = _post(client, "/api/v1/selection/projects", project_payload)
    assert response.status_code == 201, response.text
    return response.json()


def _seed_confirmed_snapshot(client: TestClient) -> tuple[UUID, UUID]:
    source_product_id = uuid4()
    snapshot_id = uuid4()
    sku_id = uuid4()
    captured_at = datetime.now(UTC) - timedelta(hours=1)
    with client.app.state.test_session_factory.begin() as session:
        session.add(
            SourceProduct(
                id=source_product_id,
                organization_id=ORGANIZATION_ID,
                account_id=ACCOUNT_ID,
                source_platform="1688",
                supplier_product_id="1688-95001",
                canonical_product_url="https://detail.1688.com/offer/168895001.html",
            )
        )
        session.add(
            CaptureSnapshot(
                id=snapshot_id,
                organization_id=ORGANIZATION_ID,
                account_id=ACCOUNT_ID,
                source_product_id=source_product_id,
                semantic_digest="a" * 64,
                manifest_json={
                    "title_zh": "Travel organizer with confirmed source data",
                    "supplier_name": "Verified 1688 Supplier",
                    "thumbnail_url": "https://img.example.test/1688-95001-main.webp",
                },
                status=SnapshotStatus.CONFIRMED,
                first_captured_at=captured_at,
                confirmed_at=captured_at + timedelta(minutes=1),
            )
        )
        session.add(
            Sku(
                id=sku_id,
                organization_id=ORGANIZATION_ID,
                account_id=ACCOUNT_ID,
                source_product_id=source_product_id,
                supplier_sku_id="1688-95001-BLUE",
                identity_kind=SkuIdentityKind.SUPPLIER_ID,
                identity_value="1688-95001-BLUE",
                lifecycle_status=SkuLifecycleStatus.ACTIVE,
                last_seen_snapshot_id=snapshot_id,
            )
        )
        session.add(
            SnapshotSku(
                organization_id=ORGANIZATION_ID,
                account_id=ACCOUNT_ID,
                source_product_id=source_product_id,
                snapshot_id=snapshot_id,
                sku_id=sku_id,
                supplier_sku_id_observed="1688-95001-BLUE",
                supplier_sku_name_zh="Blue",
                attributes_json=[{"name": "Color", "value": "Blue"}],
                attributes_digest="b" * 64,
                price_cny=Decimal("18.50"),
                minimum_order_quantity=Decimal("2"),
            )
        )
    return source_product_id, snapshot_id


def _create_run(
    client: TestClient, project_id: str
) -> tuple[dict[str, object], list[dict[str, object]]]:
    response = _post(client, f"/api/v1/selection/projects/{project_id}/runs")
    assert response.status_code == 201, response.text
    run = response.json()
    result_response = client.get(f"/api/v1/selection/runs/{run['id']}/results")
    assert result_response.status_code == 200, result_response.text
    return run, result_response.json()["items"]


def test_project_crud_is_scoped_and_optimistically_versioned(
    client: TestClient,
    project_payload: dict[str, object],
) -> None:
    created = _create_project(client, project_payload)
    assert created["name"] == project_payload["name"]
    assert created["presets"] == project_payload["presets"]
    assert created["conditions"] == project_payload["conditions"]
    assert created["gates"] == project_payload["gates"]
    assert created["row_version"] == 1
    assert created["status"] == "ACTIVE"
    assert created["external_write"] is False

    listed = client.get("/api/v1/selection/projects")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == created["id"]
    assert listed.json()["external_write"] is False

    updated = _patch(
        client,
        f"/api/v1/selection/projects/{created['id']}",
        {
            "expected_row_version": 1,
            "name": "Reusable Russia selection policy",
            "conditions": {"source_platform": "1688", "max_purchase_price": 25},
            "gates": {"minimum_score": 80},
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["row_version"] == 2
    assert updated.json()["name"] == "Reusable Russia selection policy"

    conflict = _patch(
        client,
        f"/api/v1/selection/projects/{created['id']}",
        {"expected_row_version": 1, "name": "Stale update must not win"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "ROW_VERSION_CONFLICT"


def test_run_without_confirmed_snapshot_is_truthful_empty_and_zero_write(
    client: TestClient,
    project_payload: dict[str, object],
) -> None:
    project = _create_project(client, project_payload)
    run, results = _create_run(client, str(project["id"]))

    assert run["status"] == "COMPLETED"
    assert run["project_version"] == 1
    assert run["total_count"] == 0
    assert run["recommended_count"] == 0
    assert run["watch_count"] == 0
    assert run["eliminated_count"] == 0
    assert run["external_write"] is False
    assert "CONFIRMED_1688_CAPTURE_SNAPSHOTS" in run["coverage"]["datasets"]
    assert run["coverage"]["notes"]
    assert results == []


def test_run_applies_saved_price_and_keyword_conditions_without_fabricating_results(
    client: TestClient,
    project_payload: dict[str, object],
) -> None:
    _seed_confirmed_snapshot(client)
    filtered_payload = {
        **project_payload,
        "conditions": {
            "source_platform": "1688",
            "category": "unrelated keyword",
            "minimum_price": 1,
            "maximum_price": 10,
        },
    }
    project = _create_project(client, filtered_payload)
    run, results = _create_run(client, str(project["id"]))

    assert run["total_count"] == 0
    assert run["coverage"]["scanned_count"] == 1
    assert run["coverage"]["matched_count"] == 0
    assert run["coverage"]["excluded_count"] == 1
    assert results == []


def test_run_blocks_unsupported_selection_methods_instead_of_ignoring_them(
    client: TestClient,
    project_payload: dict[str, object],
) -> None:
    _seed_confirmed_snapshot(client)
    project = _create_project(
        client,
        {**project_payload, "presets": ["MARKET_GROWTH_WITHOUT_REAL_DATA"]},
    )
    run, results = _create_run(client, str(project["id"]))

    assert run["total_count"] == 0
    assert results == []
    assert run["coverage"]["blocked_reasons"] == [
        "UNSUPPORTED_PRESETS:MARKET_GROWTH_WITHOUT_REAL_DATA"
    ]
    assert "不会忽略配置后伪装成推荐商品" in run["coverage"]["notes"][-1]


def test_expired_unclaimed_result_is_hidden_and_cannot_be_claimed(
    client: TestClient,
    project_payload: dict[str, object],
) -> None:
    _seed_confirmed_snapshot(client)
    project = _create_project(client, project_payload)
    run, results = _create_run(client, str(project["id"]))
    result = results[0]
    with client.app.state.test_session_factory.begin() as session:
        persisted = session.get(SelectionResult, UUID(result["id"]))
        assert persisted is not None
        persisted.retention_until = datetime.now(UTC) - timedelta(seconds=1)

    listed = client.get(f"/api/v1/selection/runs/{run['id']}/results")
    assert listed.status_code == 200
    assert listed.json()["items"] == []
    assert listed.json()["external_write"] is False

    claim = _post(
        client,
        f"/api/v1/selection/results/{result['id']}/claim",
        {
            "product_code": "GX-EXPIRED-MUST-NOT-CLAIM",
            "name": "Expired candidate",
            "expected_row_version": result["row_version"],
        },
        idempotency_key="selection-expired-result",
    )
    assert claim.status_code == 410
    assert claim.json()["code"] == "SELECTION_RESULT_EXPIRED"


def test_run_materializes_real_snapshot_result_and_candidate_relation(
    client: TestClient,
    project_payload: dict[str, object],
) -> None:
    source_product_id, snapshot_id = _seed_confirmed_snapshot(client)
    project = _create_project(client, project_payload)
    run, results = _create_run(client, str(project["id"]))

    assert run["total_count"] == 1
    assert run["recommended_count"] == 1
    assert run["external_write"] is False
    result = results[0]
    assert result["source_kind"] == "1688_CAPTURE_SNAPSHOT"
    assert result["source_product_id"] == str(source_product_id)
    assert result["snapshot_id"] == str(snapshot_id)
    assert result["title"] == "Travel organizer with confirmed source data"
    assert result["thumbnail_url"].endswith("1688-95001-main.webp")
    assert result["supplier_name"] == "Verified 1688 Supplier"
    assert result["purchase_price"] == "18.50"
    assert result["classification"] == "RECOMMENDED"
    assert result["score"] >= 70
    assert result["candidate_id"] is not None
    assert result["claimed_master_product_id"] is None
    assert result["row_version"] == 1
    assert result["external_write"] is False
    retention_until = datetime.fromisoformat(result["retention_until"])
    assert timedelta(days=6, hours=23) <= retention_until - datetime.now(UTC)
    assert retention_until - datetime.now(UTC) <= timedelta(days=7, minutes=1)

    with client.app.state.test_session_factory() as session:
        persisted = session.scalar(
            select(SelectionResult).where(SelectionResult.id == UUID(result["id"]))
        )
        candidate = session.scalar(
            select(CandidateProduct).where(
                CandidateProduct.id == UUID(result["candidate_id"])
            )
        )
        assert persisted is not None
        assert candidate is not None
        assert persisted.candidate_id == candidate.id
        assert candidate.source_product_id == source_product_id
        assert candidate.snapshot_id == snapshot_id


def test_projects_runs_and_results_are_hidden_across_organization_and_space(
    client: TestClient,
    project_payload: dict[str, object],
) -> None:
    _seed_confirmed_snapshot(client)
    project = _create_project(client, project_payload)
    run, results = _create_run(client, str(project["id"]))
    assert len(results) == 1

    active_context = client.app.state.test_tenant_context
    for organization_id, business_space_id in (
        (ORGANIZATION_ID, OTHER_BUSINESS_SPACE_ID),
        (OTHER_ORGANIZATION_ID, BUSINESS_SPACE_ID),
    ):
        active_context["value"] = TenantContext(
            account_id=ACCOUNT_ID,
            organization_id=organization_id,
            business_space_id=business_space_id,
            capabilities=frozenset({"product:read", "sku:configure"}),
        )
        assert client.get("/api/v1/selection/projects").json()["items"] == []
        hidden_project = _patch(
            client,
            f"/api/v1/selection/projects/{project['id']}",
            {"expected_row_version": 1, "name": "Cross-tenant mutation"},
        )
        assert hidden_project.status_code == 404
        hidden_results = client.get(
            f"/api/v1/selection/runs/{run['id']}/results"
        )
        assert hidden_results.status_code == 404


def test_claim_requires_idempotency_and_version_and_builds_master_product_graph(
    client: TestClient,
    project_payload: dict[str, object],
) -> None:
    source_product_id, _ = _seed_confirmed_snapshot(client)
    project = _create_project(client, project_payload)
    _, results = _create_run(client, str(project["id"]))
    result = results[0]
    endpoint = f"/api/v1/selection/results/{result['id']}/claim"
    payload = {
        "product_code": "GX-SELECTED-95001",
        "name": "Selected travel organizer",
        "expected_row_version": result["row_version"],
    }

    missing_key = _post(client, endpoint, payload)
    assert missing_key.status_code == 400
    assert missing_key.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"

    version_conflict = _post(
        client,
        endpoint,
        {**payload, "expected_row_version": 999},
        idempotency_key="selection-claim-version-conflict",
    )
    assert version_conflict.status_code == 409
    assert version_conflict.json()["code"] == "ROW_VERSION_CONFLICT"

    first = _post(
        client,
        endpoint,
        payload,
        idempotency_key="selection-claim-95001",
    )
    assert first.status_code in {200, 201}, first.text
    assert first.json()["external_write"] is False
    assert first.json()["replayed"] is False
    product_id = first.json()["master_product"]["id"]
    assert first.json()["result"]["claimed_master_product_id"] == product_id

    replay = _post(
        client,
        endpoint,
        payload,
        idempotency_key="selection-claim-95001",
    )
    assert replay.status_code in {200, 201}, replay.text
    assert replay.json()["replayed"] is True
    assert replay.json()["master_product"]["id"] == product_id
    assert replay.json()["external_write"] is False

    alias_key = _post(
        client,
        endpoint,
        {
            **payload,
            "expected_row_version": first.json()["result"]["row_version"],
        },
        idempotency_key="selection-claim-95001-alias",
    )
    assert alias_key.status_code == 409
    assert alias_key.json()["code"] == "SELECTION_RESULT_ALREADY_CLAIMED"

    digest_conflict = _post(
        client,
        endpoint,
        {**payload, "name": "Different payload under reused key"},
        idempotency_key="selection-claim-95001",
    )
    assert digest_conflict.status_code == 409
    assert digest_conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    with client.app.state.test_session_factory() as session:
        product = session.get(MasterProduct, UUID(product_id))
        assert product is not None
        assert product.organization_id == ORGANIZATION_ID
        assert product.business_space_id == BUSINESS_SPACE_ID
        assert session.scalar(
            select(func.count()).select_from(MasterProduct).where(
                MasterProduct.id == product.id
            )
        ) == 1
        variants = session.scalars(
            select(MasterVariant).where(MasterVariant.product_id == product.id)
        ).all()
        assert len(variants) == 1
        assert variants[0].sku_code.startswith("GX-SELECTED-95001-")
        assert len(variants[0].sku_code) <= 100
        assert variants[0].option_values_json["source_sku_id"]
        assert variants[0].option_values_json["source_attributes"] == [
            {"name": "Color", "value": "Blue"}
        ]
        source = session.scalar(
            select(ProductSource).where(ProductSource.product_id == product.id)
        )
        assert source is not None
        assert source.source_type == "1688"
        assert source.external_id == "1688-95001"
        assert source.purchase_price == Decimal("18.5000")
        claimed_result = session.get(SelectionResult, UUID(result["id"]))
        assert claimed_result is not None
        assert claimed_result.claimed_master_product_id == product.id
        assert claimed_result.row_version == 2
        candidate = session.get(CandidateProduct, claimed_result.candidate_id)
        assert candidate is not None
        assert candidate.claimed_master_product_id == product.id
        assert candidate.source_product_id == source_product_id


def test_claim_links_to_existing_master_product_for_an_already_claimed_source(
    client: TestClient,
    project_payload: dict[str, object],
) -> None:
    _seed_confirmed_snapshot(client)
    project = _create_project(client, project_payload)
    _, results = _create_run(client, str(project["id"]))
    result = results[0]

    existing_product_id = uuid4()
    with client.app.state.test_session_factory.begin() as session:
        session.add(
            MasterProduct(
                id=existing_product_id,
                organization_id=ORGANIZATION_ID,
                business_space_id=BUSINESS_SPACE_ID,
                product_code="GX-EXISTING-95001",
                name="Existing standard product",
                created_by_account_id=ACCOUNT_ID,
            )
        )
        session.add(
            ProductSource(
                organization_id=ORGANIZATION_ID,
                business_space_id=BUSINESS_SPACE_ID,
                product_id=existing_product_id,
                source_type="1688",
                external_id="1688-95001",
                url="https://detail.1688.com/offer/168895001.html",
                is_primary=True,
                purchase_price=Decimal("18.50"),
                currency="CNY",
                source_snapshot_json={},
                business_data_json={},
            )
        )

    response = _post(
        client,
        f"/api/v1/selection/results/{result['id']}/claim",
        {
            "product_code": "GX-MUST-NOT-BE-CREATED",
            "name": "Must return the already claimed product",
            "expected_row_version": result["row_version"],
        },
        idempotency_key="selection-existing-source-95001",
    )

    assert response.status_code == 200, response.text
    assert response.json()["master_product"]["id"] == str(existing_product_id)
    assert response.json()["replayed"] is True
    assert response.json()["external_write"] is False
    with client.app.state.test_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(MasterProduct)) == 1
        persisted_result = session.get(SelectionResult, UUID(result["id"]))
        assert persisted_result is not None
        assert persisted_result.claimed_master_product_id == existing_product_id
        candidate = session.get(CandidateProduct, persisted_result.candidate_id)
        assert candidate is not None
        assert candidate.claimed_master_product_id == existing_product_id
