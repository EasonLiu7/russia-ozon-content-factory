from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import Integer, create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import Base
from app.model_registry import register_models
from app.modules.production.enums import ProductionSelectionStatus
from app.modules.production.models import ProductionConfigCommand, SkuProductionConfig


def test_production_models_register_expected_tables_and_composite_boundaries() -> None:
    register_models()

    config = SkuProductionConfig.__table__
    command = ProductionConfigCommand.__table__
    assert config.name == "sku_production_configs"
    assert command.name == "production_config_commands"
    assert config.primary_key.columns.keys() == ["sku_id"]
    assert all(
        isinstance(config.c[column_name].type, Integer)
        for column_name in (
            "main_count",
            "scene_count",
            "benefit_count",
            "dimension_count",
            "usage_count",
            "package_count",
            "comparison_count",
        )
    )
    assert {"account_id", "source_product_id", "sku_id"} <= {
        column.name for constraint in config.foreign_key_constraints for column in constraint.columns
    }
    assert any(
        foreign_key.ondelete == "RESTRICT"
        for constraint in config.foreign_key_constraints
        for foreign_key in constraint.elements
    )
    assert any(
        constraint.name == "uq_production_config_commands_org_account_key"
        for constraint in command.constraints
    )
    digest_constraint = next(
        constraint
        for constraint in config.constraints
        if constraint.name == "ck_sku_production_configs_dimension_evidence_digest"
    )
    assert "dimension_evidence_digest IS NULL OR" in str(digest_constraint.sqltext)
    assert "lower(dimension_evidence_digest) = dimension_evidence_digest" in str(
        digest_constraint.sqltext
    )


@pytest.mark.parametrize(
    "digest",
    ["a" * 63, "A" * 64, "g" * 64],
)
def test_sqlite_rejects_invalid_dimension_evidence_digest(digest: str) -> None:
    register_models()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    payload = _selected_dimension_config_payload(digest=digest)

    with engine.begin() as connection, pytest.raises(IntegrityError):
        connection.execute(SkuProductionConfig.__table__.insert().values(payload))


def test_sqlite_accepts_lowercase_sha256_dimension_evidence_digest() -> None:
    register_models()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(
            SkuProductionConfig.__table__.insert().values(
                _selected_dimension_config_payload(digest="a" * 64)
            )
        )


def test_production_command_rejects_noncanonical_or_unsafe_json() -> None:
    register_models()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            ProductionConfigCommand(
            account_id=uuid4(),
            idempotency_key="test-key",
            operation="configure_one",
            request_digest="a" * 64,
            response_json={"access_token": "secret"},
        )
        )
        with pytest.raises(ValueError, match="sensitive"):
            session.flush()
        session.rollback()
        session.add(
            ProductionConfigCommand(
            account_id=uuid4(),
            idempotency_key="test-key",
            operation="configure_one",
            request_digest="A" * 64,
            response_json={"status": "RESERVED"},
        )
        )
        with pytest.raises(ValueError, match="SHA-256"):
            session.flush()


@pytest.mark.parametrize(
    ("response_json", "message"),
    [
        ({str(index): index for index in range(101)}, "field count"),
        ({"items": list(range(101))}, "item count"),
        ({"nested": {"nested": {"nested": {"nested": {"nested": {"nested": {"nested": {"nested": {"nested": "too deep"}}}}}}}}}, "depth"),
    ],
)
def test_production_command_rejects_json_beyond_runtime_boundaries(
    response_json: dict[str, object], message: str
) -> None:
    register_models()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            ProductionConfigCommand(
                account_id=uuid4(),
                idempotency_key="test-key",
                operation="configure_one",
                request_digest="a" * 64,
                response_json=response_json,
            )
        )
        with pytest.raises(ValueError, match=message):
            session.flush()


@pytest.mark.parametrize(
    "values",
    [
        {"selection_status": "PENDING", "main_count": 1},
        {"selection_status": "SELECTED"},
        {"selection_status": "SELECTED", "main_count": 11},
        {"selection_status": "SELECTED", "main_count": 10, "scene_count": 10, "benefit_count": 10, "usage_count": 1},
        {"selection_status": "INSUFFICIENT_DATA"},
        {"selection_status": "PENDING", "insufficient_reason": "unexpected"},
        {"selection_status": "SELECTED", "dimension_count": 1, "dimension_evidence_digest": "d" * 64},
        {"selection_status": "SELECTED", "dimension_count": 1, "dimension_evidence_snapshot_id": uuid4()},
    ],
)
def test_sqlite_rejects_each_invalid_config_constraint_combination(
    values: dict[str, object]
) -> None:
    register_models()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    payload: dict[str, object] = {
        "sku_id": uuid4(),
        "account_id": uuid4(),
        "source_product_id": uuid4(),
        "selection_status": ProductionSelectionStatus.PENDING.value,
        "main_count": 0,
        "scene_count": 0,
        "benefit_count": 0,
        "dimension_count": 0,
        "usage_count": 0,
        "package_count": 0,
        "comparison_count": 0,
        "row_version": 1,
    }
    payload.update(values)

    with engine.begin() as connection, pytest.raises(IntegrityError):
        connection.execute(SkuProductionConfig.__table__.insert().values(payload))


def test_sqlite_enforces_account_idempotency_key_uniqueness() -> None:
    register_models()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    account_id = uuid4()
    values = {
        "account_id": account_id,
        "idempotency_key": "same-key",
        "operation": "configure_one",
        "request_digest": "a" * 64,
        "response_json": {"status": "RESERVED"},
    }
    with engine.begin() as connection:
        connection.execute(ProductionConfigCommand.__table__.insert().values(id=uuid4(), **values))
        with pytest.raises(IntegrityError):
            connection.execute(ProductionConfigCommand.__table__.insert().values(id=uuid4(), **values))


def test_sqlite_rejects_invalid_config_constraint_combinations() -> None:
    register_models()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    account_id = uuid4()
    source_product_id = uuid4()
    sku_id = uuid4()

    with Session(engine) as session:
        with pytest.raises(IntegrityError):
            session.execute(
                SkuProductionConfig.__table__.insert().values(
                    sku_id=sku_id,
                    account_id=account_id,
                    source_product_id=source_product_id,
                    selection_status=ProductionSelectionStatus.PENDING.value,
                    main_count=1,
                    scene_count=0,
                    benefit_count=0,
                    dimension_count=0,
                    usage_count=0,
                    package_count=0,
                    comparison_count=0,
                    row_version=1,
                )
            )


def _selected_dimension_config_payload(*, digest: str) -> dict[str, object]:
    return {
        "sku_id": uuid4(),
        "account_id": uuid4(),
        "source_product_id": uuid4(),
        "selection_status": ProductionSelectionStatus.SELECTED.value,
        "main_count": 0,
        "scene_count": 0,
        "benefit_count": 0,
        "dimension_count": 1,
        "usage_count": 0,
        "package_count": 0,
        "comparison_count": 0,
        "dimension_evidence_snapshot_id": uuid4(),
        "dimension_evidence_digest": digest,
        "row_version": 1,
    }
