from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.catalog.models import CaptureSnapshot, Sku, SourceProduct
from app.modules.catalog.repository import CatalogRepository
from app.modules.catalog.service import CatalogServiceError
from app.modules.catalog.types import (
    CatalogErrorCode,
    SkuIdentityKind,
    SkuLifecycleStatus,
    SnapshotStatus,
)


@pytest.fixture()
def lifecycle_database() -> tuple[sessionmaker[Session], UUID, UUID, UUID, UUID]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    account_id, product_id, snapshot_id, sku_id = (uuid4() for _ in range(4))
    with factory.begin() as session:
        session.add(Account(id=account_id, email_normalized=f"{account_id}@test", password_hash="x"))
        session.add(
            SourceProduct(
                id=product_id,
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="p-1",
                canonical_product_url="https://detail.1688.com/offer/p-1.html",
            )
        )
        session.add(
            CaptureSnapshot(
                id=snapshot_id,
                account_id=account_id,
                source_product_id=product_id,
                schema_version="1.1",
                semantic_digest="a" * 64,
                manifest_json={},
                status=SnapshotStatus.DRAFT,
                first_captured_at=datetime.now(UTC),
            )
        )
        session.add(
            Sku(
                id=sku_id,
                account_id=account_id,
                source_product_id=product_id,
                supplier_sku_id="sku-1",
                identity_kind=SkuIdentityKind.SUPPLIER_ID,
                identity_value="sku-1",
                identity_needs_review=False,
                lifecycle_status=SkuLifecycleStatus.ACTIVE,
                row_version=1,
            )
        )
    try:
        yield factory, account_id, product_id, snapshot_id, sku_id
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_lifecycle_update_is_single_statement_compare_and_swap(
    lifecycle_database: tuple[sessionmaker[Session], UUID, UUID, UUID, UUID],
) -> None:
    factory, account_id, product_id, snapshot_id, sku_id = lifecycle_database
    with factory.begin() as session:
        updated = CatalogRepository(session).update_sku_lifecycle(
            account_id=account_id,
            source_product_id=product_id,
            sku_id=sku_id,
            expected_row_version=1,
            new_status=SkuLifecycleStatus.MISSING_LATEST,
            last_seen_snapshot_id=snapshot_id,
        )
        assert updated.row_version == 2
        assert updated.lifecycle_status is SkuLifecycleStatus.MISSING_LATEST

    with factory.begin() as session:
        with pytest.raises(CatalogServiceError) as raised:
            CatalogRepository(session).update_sku_lifecycle(
                account_id=account_id,
                source_product_id=product_id,
                sku_id=sku_id,
                expected_row_version=1,
                new_status=SkuLifecycleStatus.ACTIVE,
                last_seen_snapshot_id=None,
            )
    assert raised.value.code is CatalogErrorCode.VERSION_CONFLICT
    with factory() as session:
        stored = session.scalar(select(Sku).where(Sku.id == sku_id))
        assert stored is not None
        assert stored.lifecycle_status is SkuLifecycleStatus.MISSING_LATEST
        assert stored.row_version == 2


def test_lifecycle_update_rejects_wrong_account_without_overwrite(
    lifecycle_database: tuple[sessionmaker[Session], UUID, UUID, UUID, UUID],
) -> None:
    factory, _, product_id, _, sku_id = lifecycle_database
    with factory.begin() as session:
        with pytest.raises(CatalogServiceError) as raised:
            CatalogRepository(session).update_sku_lifecycle(
                account_id=uuid4(),
                source_product_id=product_id,
                sku_id=sku_id,
                expected_row_version=1,
                new_status=SkuLifecycleStatus.RETIRED_CONFIRMED,
                last_seen_snapshot_id=None,
            )
    assert raised.value.code is CatalogErrorCode.VERSION_CONFLICT


def test_lifecycle_update_rejects_same_account_wrong_product_without_overwrite(
    lifecycle_database: tuple[sessionmaker[Session], UUID, UUID, UUID, UUID],
) -> None:
    factory, account_id, _, _, sku_id = lifecycle_database
    wrong_product_id = uuid4()
    with factory.begin() as session:
        session.add(
            SourceProduct(
                id=wrong_product_id,
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="p-2",
                canonical_product_url="https://detail.1688.com/offer/p-2.html",
            )
        )

    with factory.begin() as session:
        with pytest.raises(CatalogServiceError) as raised:
            CatalogRepository(session).update_sku_lifecycle(
                account_id=account_id,
                source_product_id=wrong_product_id,
                sku_id=sku_id,
                expected_row_version=1,
                new_status=SkuLifecycleStatus.RETIRED_CONFIRMED,
                last_seen_snapshot_id=None,
            )

    assert raised.value.code is CatalogErrorCode.VERSION_CONFLICT
    with factory() as session:
        stored = session.get(Sku, sku_id)
        assert stored is not None
        assert stored.lifecycle_status is SkuLifecycleStatus.ACTIVE
        assert stored.row_version == 1
