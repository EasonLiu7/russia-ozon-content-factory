from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.event import listen, remove
from sqlalchemy.orm import Session

from app.modules.production.models import ProductionConfigCommand, SkuProductionConfig
from app.modules.production.repository import ProductionRepository
from tests.production.fixtures import (
    make_account,
    make_product,
    make_sku,
    make_snapshot,
    make_snapshot_sku,
)
from app.modules.catalog.types import SnapshotStatus


OWNER_ID = UUID(int=1)
OUTSIDER_ID = UUID(int=2)
PRODUCT_ID = UUID(int=10)
OUTSIDER_PRODUCT_ID = UUID(int=11)
CURRENT_SNAPSHOT_ID = UUID(int=20)
OLD_SNAPSHOT_ID = UUID(int=21)
DRAFT_SNAPSHOT_ID = UUID(int=22)
SKU_A_ID = UUID(int=30)
SKU_B_ID = UUID(int=31)
SKU_C_ID = UUID(int=32)
SKU_D_ID = UUID(int=33)
DRAFT_SKU_ID = UUID(int=34)
OUTSIDER_SKU_ID = UUID(int=35)


def test_product_skus_is_account_scoped_uses_last_confirmed_snapshot_and_is_stable(
    session: Session,
) -> None:
    session.add_all(
        [
            make_account(account_id=OWNER_ID, email="owner@example.test"),
            make_account(account_id=OUTSIDER_ID, email="outsider@example.test"),
            make_product(
                account_id=OWNER_ID, product_id=PRODUCT_ID, supplier_product_id="owner-product"
            ),
            make_product(
                account_id=OUTSIDER_ID,
                product_id=OUTSIDER_PRODUCT_ID,
                supplier_product_id="outsider-product",
            ),
            make_snapshot(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                snapshot_id=OLD_SNAPSHOT_ID,
                digest="a" * 64,
                status=SnapshotStatus.CONFIRMED,
            ),
            make_snapshot(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                snapshot_id=CURRENT_SNAPSHOT_ID,
                digest="b" * 64,
                status=SnapshotStatus.CONFIRMED,
            ),
            make_snapshot(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                snapshot_id=DRAFT_SNAPSHOT_ID,
                digest="c" * 64,
                status=SnapshotStatus.DRAFT,
            ),
            make_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                sku_id=SKU_A_ID,
                last_seen_snapshot_id=CURRENT_SNAPSHOT_ID,
            ),
            make_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                sku_id=SKU_B_ID,
                last_seen_snapshot_id=CURRENT_SNAPSHOT_ID,
            ),
            make_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                sku_id=SKU_C_ID,
                last_seen_snapshot_id=None,
            ),
            make_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                sku_id=SKU_D_ID,
                last_seen_snapshot_id=None,
            ),
            make_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                sku_id=DRAFT_SKU_ID,
                last_seen_snapshot_id=DRAFT_SNAPSHOT_ID,
            ),
            make_sku(
                account_id=OUTSIDER_ID,
                product_id=OUTSIDER_PRODUCT_ID,
                sku_id=OUTSIDER_SKU_ID,
                last_seen_snapshot_id=None,
            ),
            make_snapshot_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                snapshot_id=OLD_SNAPSHOT_ID,
                snapshot_sku_id=UUID(int=99),
                sku_id=SKU_A_ID,
                attributes_json=[{"颜色": "旧红色"}],
            ),
            make_snapshot_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                snapshot_id=CURRENT_SNAPSHOT_ID,
                snapshot_sku_id=UUID(int=20),
                sku_id=SKU_A_ID,
                attributes_json=[{"颜色": "当前红色"}],
            ),
            make_snapshot_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                snapshot_id=CURRENT_SNAPSHOT_ID,
                snapshot_sku_id=UUID(int=10),
                sku_id=SKU_B_ID,
                attributes_json=[{"颜色": "当前蓝色"}],
            ),
        ]
    )
    session.commit()

    contexts = ProductionRepository(session).product_skus(
        account_id=OWNER_ID, source_product_id=PRODUCT_ID
    )

    assert [context.sku.id for context in contexts] == [
        SKU_B_ID,
        SKU_A_ID,
        SKU_C_ID,
        SKU_D_ID,
        DRAFT_SKU_ID,
    ]
    current = next(context for context in contexts if context.sku.id == SKU_A_ID)
    assert current.snapshot is not None
    assert current.snapshot.id == CURRENT_SNAPSHOT_ID
    assert current.snapshot_sku is not None
    assert current.snapshot_sku.attributes_json == [{"颜色": "当前红色"}]
    draft = next(context for context in contexts if context.sku.id == DRAFT_SKU_ID)
    assert draft.snapshot is None
    assert draft.snapshot_sku is None
    assert ProductionRepository(session).product_skus(
        account_id=OUTSIDER_ID, source_product_id=PRODUCT_ID
    ) == []


def test_context_and_optional_config_are_hidden_cross_account_without_implicit_write(
    session: Session,
) -> None:
    session.add_all(
        [
            make_account(account_id=OWNER_ID, email="owner@example.test"),
            make_account(account_id=OUTSIDER_ID, email="outsider@example.test"),
            make_product(
                account_id=OWNER_ID, product_id=PRODUCT_ID, supplier_product_id="owner-product"
            ),
            make_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                sku_id=SKU_A_ID,
                last_seen_snapshot_id=None,
            ),
        ]
    )
    session.commit()
    repository = ProductionRepository(session)

    context = repository.sku_context(
        account_id=OWNER_ID, sku_id=SKU_A_ID, for_update=False
    )

    assert context is not None
    assert context.config is None
    assert repository.config_by_sku(account_id=OWNER_ID, sku_id=SKU_A_ID) is None
    assert session.scalars(select(SkuProductionConfig)).all() == []
    assert repository.sku_context(
        account_id=OUTSIDER_ID, sku_id=SKU_A_ID, for_update=False
    ) is None
    assert repository.config_by_sku(account_id=OUTSIDER_ID, sku_id=SKU_A_ID) is None


def test_sku_context_locks_only_the_sku_and_get_context_does_not_lock(session: Session) -> None:
    session.add_all(
        [
            make_account(account_id=OWNER_ID, email="owner@example.test"),
            make_product(
                account_id=OWNER_ID, product_id=PRODUCT_ID, supplier_product_id="owner-product"
            ),
            make_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                sku_id=SKU_A_ID,
                last_seen_snapshot_id=None,
            ),
        ]
    )
    session.commit()
    statements: list[object] = []

    def record_statement(execute_state: object) -> None:
        statements.append(execute_state.statement)  # type: ignore[attr-defined]

    listen(session, "do_orm_execute", record_statement)
    try:
        assert ProductionRepository(session).sku_context(
            account_id=OWNER_ID, sku_id=SKU_A_ID, for_update=True
        ) is not None
        assert len(statements) == 2
        lock_sql = str(statements[0].compile(dialect=postgresql.dialect()))  # type: ignore[attr-defined]
        context_sql = str(statements[1].compile(dialect=postgresql.dialect()))  # type: ignore[attr-defined]
        assert "FOR UPDATE OF skus" in lock_sql
        assert "LEFT OUTER JOIN sku_production_configs" not in lock_sql
        assert "FOR UPDATE" not in context_sql
        statements.clear()

        assert ProductionRepository(session).sku_context(
            account_id=OWNER_ID, sku_id=SKU_A_ID, for_update=False
        ) is not None
        assert len(statements) == 1
        get_sql = str(statements[0].compile(dialect=postgresql.dialect()))  # type: ignore[attr-defined]
        assert "FOR UPDATE" not in get_sql
    finally:
        remove(session, "do_orm_execute", record_statement)


def test_compare_and_swap_requires_account_sku_and_version_then_increments(session: Session) -> None:
    session.add_all(
        [
            make_account(account_id=OWNER_ID, email="owner@example.test"),
            make_account(account_id=OUTSIDER_ID, email="outsider@example.test"),
            make_product(
                account_id=OWNER_ID, product_id=PRODUCT_ID, supplier_product_id="owner-product"
            ),
            make_sku(
                account_id=OWNER_ID,
                product_id=PRODUCT_ID,
                sku_id=SKU_A_ID,
                last_seen_snapshot_id=None,
            ),
        ]
    )
    config = SkuProductionConfig(
        sku_id=SKU_A_ID,
        account_id=OWNER_ID,
        source_product_id=PRODUCT_ID,
    )
    session.add(config)
    session.commit()
    repository = ProductionRepository(session)

    values = _pending_values()
    assert repository.compare_and_swap_config(
        account_id=OUTSIDER_ID,
        sku_id=SKU_A_ID,
        expected_version=1,
        values=values,
    ) is None
    assert repository.compare_and_swap_config(
        account_id=OWNER_ID,
        sku_id=SKU_A_ID,
        expected_version=2,
        values=values,
    ) is None
    updated = repository.compare_and_swap_config(
        account_id=OWNER_ID,
        sku_id=SKU_A_ID,
        expected_version=1,
        values=values,
    )

    assert updated is not None
    assert updated.row_version == 2
    assert repository.compare_and_swap_config(
        account_id=OWNER_ID,
        sku_id=SKU_A_ID,
        expected_version=1,
        values=values,
    ) is None


def test_idempotency_commands_are_account_scoped_flushed_and_transaction_owned(
    session: Session,
) -> None:
    session.add_all(
        [
            make_account(account_id=OWNER_ID, email="owner@example.test"),
            make_account(account_id=OUTSIDER_ID, email="outsider@example.test"),
        ]
    )
    session.commit()
    repository = ProductionRepository(session)

    command = repository.reserve_command(
        account_id=OWNER_ID,
        idempotency_key="configure-sku-a",
        operation="configure_one",
        request_digest="d" * 64,
    )

    assert command.response_json == {"status": "RESERVED"}
    assert repository.command_by_key(
        account_id=OWNER_ID, idempotency_key="configure-sku-a"
    ) is command
    assert repository.command_by_key(
        account_id=OUTSIDER_ID, idempotency_key="configure-sku-a"
    ) is None
    with pytest.raises(LookupError):
        repository.finalize_command(
            account_id=OUTSIDER_ID,
            command_id=command.id,
            response_json={"status": "COMPLETED", "version": 1},
        )
    finalized = repository.finalize_command(
        account_id=OWNER_ID,
        command_id=command.id,
        response_json={"status": "COMPLETED", "version": 1},
    )
    assert finalized.response_json == {"status": "COMPLETED", "version": 1}
    assert session.in_transaction()

    session.rollback()

    assert session.scalars(select(ProductionConfigCommand)).all() == []


def _pending_values() -> dict[str, object]:
    return {
        "selection_status": "PENDING",
        "main_count": 0,
        "scene_count": 0,
        "benefit_count": 0,
        "dimension_count": 0,
        "usage_count": 0,
        "package_count": 0,
        "comparison_count": 0,
        "insufficient_reason": None,
        "dimension_evidence_snapshot_id": None,
        "dimension_evidence_digest": None,
    }
