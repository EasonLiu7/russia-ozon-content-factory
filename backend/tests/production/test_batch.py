from __future__ import annotations

from collections.abc import Iterator
from typing import cast
from uuid import UUID

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.core.container import AppContainer
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.model_registry import register_models
from app.modules.accounts.models import Account
from app.modules.accounts.router import get_current_principal
from app.modules.audit.models import AuditEvent
from app.modules.catalog.types import SnapshotStatus
from app.modules.production.enums import ProductionErrorCode, ProductionSelectionStatus
from app.modules.production.models import ProductionConfigCommand, SkuProductionConfig
from app.modules.production.rules import ImageQuantities, ProductionTarget
from app.modules.production.schemas import BatchConfigureRequest
from app.modules.production.service import (
    BatchConfigureCommand,
    BatchConfigureItemCommand,
    ConfigureCommand,
    ProductionConfigService,
    ProductionServiceError,
)
from tests.production.fixtures import make_product, make_sku, make_snapshot, make_snapshot_sku
from tests.tenancy.helpers import install_tenant_override


ACCOUNT_ID = UUID(int=1001)
OTHER_ACCOUNT_ID = UUID(int=1002)
PRODUCT_ID = UUID(int=2001)
SNAPSHOT_ID = UUID(int=3001)
SKU_IDS = (UUID(int=4001), UUID(int=4002), UUID(int=4003))


@pytest.fixture()
def engine() -> Iterator[object]:
    register_models()
    value = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(value)
    try:
        yield value
    finally:
        Base.metadata.drop_all(value)
        value.dispose()


@pytest.mark.parametrize("case", ["empty", "oversized", "duplicate"])
def test_batch_request_rejects_empty_oversized_and_duplicate_skus(case: str) -> None:
    items = {
        "empty": [],
        "oversized": [_request_item(UUID(int=index)) for index in range(1, 102)],
        "duplicate": [_request_item(SKU_IDS[0]), _request_item(SKU_IDS[0])],
    }[case]
    with pytest.raises(ValidationError):
        BatchConfigureRequest.model_validate({"items": items})


def test_configure_batch_accepts_one_hundred_distinct_skus(engine: object) -> None:
    sku_ids = tuple(UUID(int=5000 + index) for index in range(100))
    service = _service(engine, sku_ids=sku_ids)

    result = service.configure_batch(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="batch-one-hundred",
        request_id="request-one-hundred",
        command=_batch_command(*sku_ids),
    )

    assert [item.sku_id for item in result.items] == list(sku_ids)
    assert all(item.result is not None and item.error_code is None for item in result.items)


def test_configure_batch_keeps_order_and_isolates_expected_item_failures(engine: object) -> None:
    service = _service(engine, sku_ids=SKU_IDS)
    service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_IDS[0],
        idempotency_key="seed-version-one",
        request_id="request-seed",
        command=_configure_command(expected_version=0),
    )

    result = service.configure_batch(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="batch-mixed",
        request_id="request-mixed",
        command=BatchConfigureCommand(
            items=(
                BatchConfigureItemCommand(SKU_IDS[0], _configure_command(expected_version=0)),
                BatchConfigureItemCommand(
                    SKU_IDS[1], _configure_command(expected_version=0, dimension=1)
                ),
                BatchConfigureItemCommand(SKU_IDS[2], _configure_command(expected_version=0)),
            )
        ),
    )

    assert [item.sku_id for item in result.items] == list(SKU_IDS)
    assert result.items[0].error_code == ProductionErrorCode.VERSION_CONFLICT.value
    assert result.items[0].status == "FAILED"
    assert result.items[0].current_version == 1
    assert result.items[1].error_code == ProductionErrorCode.DIMENSION_EVIDENCE_REQUIRED.value
    assert result.items[1].status == "FAILED"
    assert result.items[2].result is not None
    assert result.items[2].status == "SUCCEEDED"
    with sessionmaker(bind=engine, expire_on_commit=False)() as inspect:
        assert inspect.scalars(select(SkuProductionConfig)).all()[0].sku_id == SKU_IDS[0]
        assert [config.sku_id for config in inspect.scalars(select(SkuProductionConfig)).all()] == [
            SKU_IDS[0],
            SKU_IDS[2],
        ]
        assert len(inspect.scalars(select(AuditEvent)).all()) == 2


def test_configure_batch_returns_total_limit_error_for_affected_item(engine: object) -> None:
    service = _service(engine, sku_ids=SKU_IDS[:2])
    over_limit = ConfigureCommand(
        expected_version=0,
        target=ProductionTarget(
            status=ProductionSelectionStatus.SELECTED,
            quantities=ImageQuantities(main=10, scene=10, benefit=10, usage=1),
        ),
    )

    result = service.configure_batch(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="batch-total-limit",
        request_id="request-total-limit",
        command=BatchConfigureCommand(
            items=(
                BatchConfigureItemCommand(SKU_IDS[0], over_limit),
                BatchConfigureItemCommand(
                    SKU_IDS[1], _configure_command(expected_version=0)
                ),
            )
        ),
    )

    assert result.items[0].error_code == "SKU_CONFIG_TOTAL_LIMIT_EXCEEDED"
    assert result.items[1].result is not None


def test_configure_batch_replays_original_order_without_duplicate_writes(engine: object) -> None:
    service = _service(engine, sku_ids=SKU_IDS[:2])
    command = _batch_command(*SKU_IDS[:2])

    first = service.configure_batch(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="batch-replay",
        request_id="request-first",
        command=command,
    )
    replay = service.configure_batch(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="batch-replay",
        request_id="request-replay",
        command=command,
    )

    assert replay == first
    with sessionmaker(bind=engine, expire_on_commit=False)() as inspect:
        assert len(inspect.scalars(select(SkuProductionConfig)).all()) == 2
        assert len(inspect.scalars(select(AuditEvent)).all()) == 2
        assert len(inspect.scalars(select(ProductionConfigCommand)).all()) == 1


@pytest.mark.parametrize("case", ["reordered", "changed"])
def test_configure_batch_rejects_reused_key_when_order_or_content_changes(
    engine: object, case: str
) -> None:
    service = _service(engine, sku_ids=SKU_IDS[:2])
    service.configure_batch(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="batch-reused",
        request_id="request-original",
        command=_batch_command(*SKU_IDS[:2]),
    )
    command = {
        "reordered": _batch_command(SKU_IDS[1], SKU_IDS[0]),
        "changed": BatchConfigureCommand(
            items=(BatchConfigureItemCommand(SKU_IDS[0], _configure_command(expected_version=0, main=2)),)
        ),
    }[case]

    with pytest.raises(ProductionServiceError, match="SKU_CONFIG_IDEMPOTENCY_KEY_REUSED"):
        service.configure_batch(
            account_id=ACCOUNT_ID,
            actor_id=ACCOUNT_ID,
            idempotency_key="batch-reused",
            request_id="request-changed",
            command=command,
        )


def test_configure_batch_returns_not_found_for_cross_account_item_without_writes(engine: object) -> None:
    other_sku_id = UUID(int=4999)
    service = _service(engine, sku_ids=(SKU_IDS[0],), other_sku_id=other_sku_id)

    result = service.configure_batch(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="batch-cross-account",
        request_id="request-cross-account",
        command=_batch_command(SKU_IDS[0], other_sku_id),
    )

    assert result.items[0].result is not None
    assert result.items[1].error_code == "SKU_CONFIG_NOT_FOUND"
    with sessionmaker(bind=engine, expire_on_commit=False)() as inspect:
        assert [config.sku_id for config in inspect.scalars(select(SkuProductionConfig)).all()] == [
            SKU_IDS[0]
        ]


def test_batch_api_returns_ordered_partial_success(engine: object, test_settings) -> None:
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    _service(engine, sku_ids=SKU_IDS)
    application = create_app(
        settings=test_settings,
        container=AppContainer(
            settings=test_settings,
            session_factory=factory,
            redis_client=cast(object, object()),
        ),
    )
    application.dependency_overrides[get_current_principal] = lambda: AuthenticatedPrincipal(
        account_id=ACCOUNT_ID,
        email_normalized="owner@example.test",
        roles=frozenset({"operator"}),
        capabilities=frozenset({"sku:configure"}),
    )
    install_tenant_override(
        application,
        application.dependency_overrides[get_current_principal],
    )

    request_items = [_request_item(sku_id) for sku_id in SKU_IDS]
    request_items[1]["quantities"] = {
        "main": 10,
        "scene": 10,
        "benefit": 10,
        "dimension": 0,
        "usage": 1,
        "package": 0,
        "comparison": 0,
    }

    with TestClient(application, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/v1/skus/batch-production-config",
            headers={"Origin": "http://127.0.0.1:5173", "Idempotency-Key": "batch-api"},
            json={"items": request_items},
        )

    assert response.status_code == 200
    assert [item["sku_id"] for item in response.json()["items"]] == [
        str(sku_id) for sku_id in SKU_IDS
    ]
    items = response.json()["items"]
    assert [item["status"] for item in items] == ["SUCCEEDED", "FAILED", "SUCCEEDED"]
    assert items[0]["result"]["version"] == 1
    assert items[0]["error_code"] is None
    assert items[1]["result"] is None
    assert items[1]["error_code"] == "SKU_CONFIG_TOTAL_LIMIT_EXCEEDED"
    assert items[2]["result"]["version"] == 1
    assert items[2]["error_code"] is None


def test_configure_batch_rolls_back_all_writes_when_outer_flush_fails(engine: object) -> None:
    class FailingFlushSession(Session):
        pass

    @event.listens_for(FailingFlushSession, "before_flush")
    def fail_outer_flush(_session: Session, _context: object, _instances: object) -> None:
        raise RuntimeError("outer flush failed")

    service = _service(engine, sku_ids=SKU_IDS[:2], session_class=FailingFlushSession)

    with pytest.raises(RuntimeError, match="outer flush failed"):
        service.configure_batch(
            account_id=ACCOUNT_ID,
            actor_id=ACCOUNT_ID,
            idempotency_key="batch-flush-failure",
            request_id="request-flush-failure",
            command=_batch_command(*SKU_IDS[:2]),
        )

    with sessionmaker(bind=engine, expire_on_commit=False)() as inspect:
        assert inspect.scalars(select(SkuProductionConfig)).all() == []
        assert inspect.scalars(select(AuditEvent)).all() == []
        assert inspect.scalars(select(ProductionConfigCommand)).all() == []


def test_configure_batch_rolls_back_all_writes_when_outer_commit_fails(engine: object) -> None:
    class FailingCommitSession(Session):
        pass

    @event.listens_for(FailingCommitSession, "before_commit")
    def fail_outer_commit(_session: Session) -> None:
        raise RuntimeError("outer commit failed")

    service = _service(
        engine,
        sku_ids=SKU_IDS[:2],
        session_class=FailingCommitSession,
    )

    with pytest.raises(RuntimeError, match="outer commit failed"):
        service.configure_batch(
            account_id=ACCOUNT_ID,
            actor_id=ACCOUNT_ID,
            idempotency_key="batch-commit-failure",
            request_id="request-commit-failure",
            command=_batch_command(*SKU_IDS[:2]),
        )

    with sessionmaker(bind=engine, expire_on_commit=False)() as inspect:
        assert inspect.scalars(select(SkuProductionConfig)).all() == []
        assert inspect.scalars(select(AuditEvent)).all() == []
        assert inspect.scalars(select(ProductionConfigCommand)).all() == []


def _service(
    engine: object,
    *,
    sku_ids: tuple[UUID, ...],
    other_sku_id: UUID | None = None,
    session_class: type[Session] = Session,
) -> ProductionConfigService:
    factory = sessionmaker(bind=engine, expire_on_commit=False, class_=session_class)
    seed_factory = sessionmaker(bind=engine, expire_on_commit=False)
    with seed_factory.begin() as session:
        session.add_all(
            [
                Account(id=ACCOUNT_ID, email_normalized="owner@example.test", password_hash="hash"),
                make_product(
                    account_id=ACCOUNT_ID,
                    product_id=PRODUCT_ID,
                    supplier_product_id="owner-product",
                ),
                make_snapshot(
                    account_id=ACCOUNT_ID,
                    product_id=PRODUCT_ID,
                    snapshot_id=SNAPSHOT_ID,
                    digest="a" * 64,
                    status=SnapshotStatus.CONFIRMED,
                ),
            ]
        )
        for sku_id in sku_ids:
            session.add(
                make_sku(
                    account_id=ACCOUNT_ID,
                    product_id=PRODUCT_ID,
                    sku_id=sku_id,
                    last_seen_snapshot_id=SNAPSHOT_ID,
                )
            )
            session.add(
                make_snapshot_sku(
                    account_id=ACCOUNT_ID,
                    product_id=PRODUCT_ID,
                    snapshot_id=SNAPSHOT_ID,
                    snapshot_sku_id=UUID(int=sku_id.int + 10_000),
                    sku_id=sku_id,
                    attributes_json=[],
                )
            )
        if other_sku_id is not None:
            other_product_id = UUID(int=2002)
            other_snapshot_id = UUID(int=3002)
            session.add_all(
                [
                    Account(
                        id=OTHER_ACCOUNT_ID,
                        email_normalized="other@example.test",
                        password_hash="hash",
                    ),
                    make_product(
                        account_id=OTHER_ACCOUNT_ID,
                        product_id=other_product_id,
                        supplier_product_id="other-product",
                    ),
                    make_snapshot(
                        account_id=OTHER_ACCOUNT_ID,
                        product_id=other_product_id,
                        snapshot_id=other_snapshot_id,
                        digest="b" * 64,
                        status=SnapshotStatus.CONFIRMED,
                    ),
                    make_sku(
                        account_id=OTHER_ACCOUNT_ID,
                        product_id=other_product_id,
                        sku_id=other_sku_id,
                        last_seen_snapshot_id=other_snapshot_id,
                    ),
                ]
            )
    return ProductionConfigService(session_factory=factory)


def _batch_command(*sku_ids: UUID) -> BatchConfigureCommand:
    return BatchConfigureCommand(
        items=tuple(
            BatchConfigureItemCommand(sku_id, _configure_command(expected_version=0))
            for sku_id in sku_ids
        )
    )


def _configure_command(*, expected_version: int, main: int = 1, dimension: int = 0) -> ConfigureCommand:
    return ConfigureCommand(
        expected_version=expected_version,
        target=ProductionTarget(
            status=ProductionSelectionStatus.SELECTED,
            quantities=ImageQuantities(main=main, dimension=dimension),
        ),
    )


def _request_item(sku_id: UUID) -> dict[str, object]:
    return {
        "sku_id": str(sku_id),
        "expected_version": 0,
        "selection_status": "SELECTED",
        "quantities": {
            "main": 1,
            "scene": 0,
            "benefit": 0,
            "dimension": 0,
            "usage": 0,
            "package": 0,
            "comparison": 0,
        },
        "insufficient_reason": None,
    }
