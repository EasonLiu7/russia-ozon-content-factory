from __future__ import annotations

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.models import AuditEvent
from app.modules.audit.service import AuditService
from app.modules.catalog.types import SnapshotStatus
from app.modules.production.enums import ProductionErrorCode, ProductionSelectionStatus
from app.modules.production.models import ProductionConfigCommand, SkuProductionConfig
from app.modules.production.rules import ImageQuantities, ProductionTarget
from app.modules.production.service import (
    BatchConfigureCommand,
    BatchConfigureItemCommand,
    ConfigureCommand,
    ProductionConfigService,
    ProductionServiceError,
)
from app.modules.storage.models import UploadBatch, UploadBatchStatus
from tests.postgresql_safety import (
    require_destructive_postgresql_test_target,
    verify_live_postgresql_test_identity,
)
from tests.production.fixtures import (
    make_account,
    make_product,
    make_sku,
    make_snapshot,
    make_snapshot_sku,
)


ACCOUNT_ID = UUID(int=7_001)
OTHER_ACCOUNT_ID = UUID(int=7_002)
PRODUCT_ID = UUID(int=7_010)
OTHER_PRODUCT_ID = UUID(int=7_011)
SNAPSHOT_ID = UUID(int=7_020)
SKU_IDS = (UUID(int=7_030), UUID(int=7_031), UUID(int=7_032))


@pytest.fixture(scope="module")
def postgresql_factory() -> Iterator[sessionmaker[Session]]:
    if os.environ.get("MIGRATION_TEST_DATABASE_URL") is None:
        pytest.skip("T07 PostgreSQL tests require an explicit MIGRATION_TEST_DATABASE_URL")
    target = require_destructive_postgresql_test_target()
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", target.url)
    engine = create_engine(target.url, isolation_level="READ COMMITTED")
    setup_complete = False
    try:
        with engine.connect() as connection:
            verify_live_postgresql_test_identity(connection, target)
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        setup_complete = True
        yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    finally:
        engine.dispose()
        if setup_complete:
            command.downgrade(config, "base")


def test_postgresql_concurrent_cas_allows_only_one_writer(
    postgresql_factory: sessionmaker[Session],
) -> None:
    _seed_graph(postgresql_factory)
    barrier = Barrier(2)

    def configure(main_count: int) -> object:
        barrier.wait()
        try:
            return _service(postgresql_factory).configure_one(
                account_id=ACCOUNT_ID,
                actor_id=ACCOUNT_ID,
                sku_id=SKU_IDS[0],
                idempotency_key=f"cas-{main_count}",
                request_id=f"request-cas-{main_count}",
                command=_command(expected_version=0, main=main_count),
            )
        except Exception as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(configure, (1, 2)))

    successes = [outcome for outcome in outcomes if not isinstance(outcome, Exception)]
    failures = [outcome for outcome in outcomes if isinstance(outcome, Exception)]
    assert len(successes) == 1
    assert len(failures) == 1
    assert isinstance(failures[0], ProductionServiceError)
    assert failures[0].code == ProductionErrorCode.VERSION_CONFLICT.value
    assert failures[0].current_version == 1
    with postgresql_factory() as session:
        config = session.get(SkuProductionConfig, SKU_IDS[0])
        assert config is not None
        assert config.row_version == 1


def test_postgresql_concurrent_idempotency_creates_one_command_and_replays(
    postgresql_factory: sessionmaker[Session],
) -> None:
    _seed_graph(postgresql_factory)
    barrier = Barrier(2)

    def configure() -> object:
        barrier.wait()
        try:
            return _service(postgresql_factory).configure_one(
                account_id=ACCOUNT_ID,
                actor_id=ACCOUNT_ID,
                sku_id=SKU_IDS[0],
                idempotency_key="same-key",
                request_id="request-same-key",
                command=_command(expected_version=0),
            )
        except Exception as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(lambda _: configure(), range(2)))

    assert not [outcome for outcome in outcomes if isinstance(outcome, Exception)]
    assert outcomes[0] == outcomes[1]
    with postgresql_factory() as session:
        assert len(session.scalars(select(SkuProductionConfig)).all()) == 1
        assert len(session.scalars(select(ProductionConfigCommand)).all()) == 1
        assert len(session.scalars(select(AuditEvent)).all()) == 1


@pytest.mark.parametrize(
    "statement",
    (
        """INSERT INTO sku_production_configs
           (sku_id, account_id, source_product_id, selection_status, main_count, scene_count,
            benefit_count, dimension_count, usage_count, package_count, comparison_count,
            row_version)
           VALUES (:sku_id, :account_id, :product_id, 'INVALID', 0, 0, 0, 0, 0, 0, 0, 1)""",
        """INSERT INTO sku_production_configs
           (sku_id, account_id, source_product_id, selection_status, main_count, scene_count,
            benefit_count, dimension_count, usage_count, package_count, comparison_count,
            row_version)
           VALUES (:sku_id, :account_id, :product_id, 'SELECTED', 11, 0, 0, 0, 0, 0, 0, 1)""",
        """INSERT INTO sku_production_configs
           (sku_id, account_id, source_product_id, selection_status, main_count, scene_count,
            benefit_count, dimension_count, usage_count, package_count, comparison_count,
            row_version)
           VALUES (:sku_id, :account_id, :product_id, 'SELECTED', 0, 0, 0, 1, 0, 0, 0, 1)""",
        """INSERT INTO sku_production_configs
           (sku_id, account_id, source_product_id, selection_status, main_count, scene_count,
            benefit_count, dimension_count, usage_count, package_count, comparison_count,
            dimension_evidence_snapshot_id, dimension_evidence_digest, row_version)
           VALUES (:sku_id, :account_id, :product_id, 'SELECTED', 0, 0, 0, 1, 0, 0, 0,
                   :snapshot_id, NULL, 1)""",
        """INSERT INTO sku_production_configs
           (sku_id, account_id, source_product_id, selection_status, main_count, scene_count,
            benefit_count, dimension_count, usage_count, package_count, comparison_count,
            dimension_evidence_snapshot_id, dimension_evidence_digest, row_version)
           VALUES (:sku_id, :account_id, :product_id, 'SELECTED', 0, 0, 0, 1, 0, 0, 0,
                   NULL, :digest, 1)""",
        """INSERT INTO sku_production_configs
           (sku_id, account_id, source_product_id, selection_status, main_count, scene_count,
            benefit_count, dimension_count, usage_count, package_count, comparison_count,
            row_version)
           VALUES (:sku_id, :other_account_id, :other_product_id, 'SELECTED', 1, 0, 0, 0, 0, 0, 0, 1)""",
    ),
)
def test_postgresql_rejects_invalid_status_quantity_evidence_and_cross_account_foreign_key(
    postgresql_factory: sessionmaker[Session], statement: str
) -> None:
    _seed_graph(postgresql_factory)
    with pytest.raises(IntegrityError):
        with postgresql_factory.begin() as session:
            session.execute(
                text(statement),
                {
                    "sku_id": SKU_IDS[0],
                    "account_id": ACCOUNT_ID,
                    "product_id": PRODUCT_ID,
                    "other_account_id": OTHER_ACCOUNT_ID,
                    "other_product_id": OTHER_PRODUCT_ID,
                    "snapshot_id": SNAPSHOT_ID,
                    "digest": "a" * 64,
                },
            )


def test_postgresql_batch_savepoint_keeps_successful_item_when_another_item_fails(
    postgresql_factory: sessionmaker[Session],
) -> None:
    _seed_graph(postgresql_factory)
    service = _service(postgresql_factory)
    service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_IDS[0],
        idempotency_key="seed-version-one",
        request_id="request-seed-version-one",
        command=_command(expected_version=0),
    )

    result = service.configure_batch(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="savepoint-mixed",
        request_id="request-savepoint-mixed",
        command=BatchConfigureCommand(
            items=(
                BatchConfigureItemCommand(SKU_IDS[0], _command(expected_version=0)),
                BatchConfigureItemCommand(SKU_IDS[1], _command(expected_version=0, main=2)),
            )
        ),
    )

    assert result.items[0].error_code == ProductionErrorCode.VERSION_CONFLICT.value
    assert result.items[1].result is not None
    with postgresql_factory() as session:
        assert {config.sku_id for config in session.scalars(select(SkuProductionConfig))} == {
            SKU_IDS[0],
            SKU_IDS[1],
        }
        assert len(session.scalars(select(AuditEvent)).all()) == 2
        assert len(session.scalars(select(ProductionConfigCommand)).all()) == 2


def _seed_graph(factory: sessionmaker[Session]) -> None:
    with factory.begin() as session:
        session.execute(text("TRUNCATE TABLE audit_events, accounts CASCADE"))
        session.add_all(
            (
                make_account(account_id=ACCOUNT_ID, email="t07-owner@example.test"),
                make_account(account_id=OTHER_ACCOUNT_ID, email="t07-other@example.test"),
            )
        )
        session.flush()
        session.add_all(
            (
                make_product(
                    account_id=ACCOUNT_ID, product_id=PRODUCT_ID, supplier_product_id="t07-product"
                ),
                make_product(
                    account_id=OTHER_ACCOUNT_ID,
                    product_id=OTHER_PRODUCT_ID,
                    supplier_product_id="t07-other-product",
                ),
            )
        )
        session.flush()
        now = datetime.now(UTC)
        session.add(
            UploadBatch(
                id=SNAPSHOT_ID,
                snapshot_id=SNAPSHOT_ID,
                account_id=ACCOUNT_ID,
                source_platform="1688",
                supplier_product_id="t07-product",
                idempotency_key="t07-seed-upload-batch",
                request_digest="a" * 64,
                status=UploadBatchStatus.CONFIRMED,
                item_count=1,
                total_byte_size=1,
                cleanup_after=now + timedelta(days=1),
                confirmed_at=now,
            )
        )
        session.flush()
        snapshot = make_snapshot(
            account_id=ACCOUNT_ID,
            product_id=PRODUCT_ID,
            snapshot_id=SNAPSHOT_ID,
            digest="a" * 64,
            status=SnapshotStatus.DRAFT,
        )
        session.add(snapshot)
        session.flush()
        for sku_id in SKU_IDS:
            session.add(
                make_sku(
                    account_id=ACCOUNT_ID,
                    product_id=PRODUCT_ID,
                    sku_id=sku_id,
                    last_seen_snapshot_id=SNAPSHOT_ID,
                )
            )
        session.flush()
        for index, sku_id in enumerate(SKU_IDS):
            session.add(
                make_snapshot_sku(
                    account_id=ACCOUNT_ID,
                    product_id=PRODUCT_ID,
                    snapshot_id=SNAPSHOT_ID,
                    snapshot_sku_id=UUID(int=7_040 + index),
                    sku_id=sku_id,
                    attributes_json=[],
                )
            )
        session.flush()
        snapshot.status = SnapshotStatus.CONFIRMED
        snapshot.confirmed_at = datetime.now(UTC)
        session.flush()


def _service(factory: sessionmaker[Session]) -> ProductionConfigService:
    return ProductionConfigService(session_factory=factory, audit_service=AuditService())


def _command(*, expected_version: int, main: int = 1) -> ConfigureCommand:
    return ConfigureCommand(
        expected_version=expected_version,
        target=ProductionTarget(
            status=ProductionSelectionStatus.SELECTED,
            quantities=ImageQuantities(main=main),
        ),
    )
