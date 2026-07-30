from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.model_registry import register_models
from app.modules.operations.commerce_sync import OzonCommerceSyncService
from app.modules.operations.models import (
    PlatformInventoryBalance,
    PlatformProductPrice,
    PlatformPromotion,
    PlatformRawSnapshot,
    PlatformSyncRun,
    PlatformWarehouse,
)
from app.modules.publication.ozon_provider import OzonCommerceSnapshot


class CommerceClient:
    def __init__(self, snapshot: OzonCommerceSnapshot) -> None:
        self.snapshot = snapshot
        self.calls = 0

    def read_commerce_snapshot(self) -> OzonCommerceSnapshot:
        self.calls += 1
        return self.snapshot


def _sessions() -> sessionmaker[Session]:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def test_commerce_sync_normalizes_prices_stocks_warehouses_and_promotions() -> None:
    sessions = _sessions()
    client = CommerceClient(
        OzonCommerceSnapshot(
            prices=(
                {
                    "product_id": 101,
                    "offer_id": "offer-101",
                    "price": {
                        "currency_code": "RUB",
                        "retail_price": "999.00",
                        "marketing_price": "899.00",
                        "old_price": "1099.00",
                        "min_price": "799.00",
                    },
                    "commissions": [{"delivery_amount": 120.5}],
                    "marketing_actions": {"actions": ["summer-sale"]},
                },
            ),
            stocks=(
                {
                    "product_id": 101,
                    "offer_id": "offer-101",
                    "stocks": [
                        {
                            "sku": 100001,
                            "type": "fbs",
                            "present": 12,
                            "reserved": 2,
                        }
                    ],
                },
            ),
            warehouses=(
                {
                    "warehouse_id": 501,
                    "name": "Moscow FBS",
                    "status": "ACTIVE",
                    "is_rfbs": False,
                },
            ),
            promotions=(
                {
                    "id": 701,
                    "title": "Summer sale",
                    "date_start": "2026-07-01T00:00:00Z",
                    "date_end": "2026-08-01T00:00:00Z",
                    "participating_products_count": 1,
                    "potential_products_count": 3,
                },
            ),
        )
    )
    service = OzonCommerceSyncService(
        sessions,
        organization_id=uuid4(),
        business_space_id=uuid4(),
        store_id=uuid4(),
        client=client,
        clock=lambda: datetime(2026, 7, 31, 2, 0, tzinfo=UTC),
    )

    result = service.sync(
        idempotency_key="commerce-sync-1",
        requested_by_account_id=uuid4(),
    )
    replay = service.sync(
        idempotency_key="commerce-sync-1",
        requested_by_account_id=uuid4(),
    )

    assert result.status == "SUCCEEDED"
    assert result.items_received == result.items_upserted == 4
    assert replay.run_id == result.run_id
    assert client.calls == 1
    with sessions() as session:
        price = session.scalar(select(PlatformProductPrice))
        assert price is not None
        assert price.marketing_price == Decimal("899.00")
        stock = session.scalar(select(PlatformInventoryBalance))
        assert stock is not None
        assert (stock.present_quantity, stock.reserved_quantity) == (12, 2)
        warehouse = session.scalar(select(PlatformWarehouse))
        assert warehouse is not None
        assert warehouse.display_name == "Moscow FBS"
        promotion = session.scalar(select(PlatformPromotion))
        assert promotion is not None
        assert promotion.potential_products_count == 3
        assert session.scalar(
            select(func.count()).select_from(PlatformRawSnapshot)
        ) == 4
        run = session.scalar(select(PlatformSyncRun))
        assert run is not None and run.resource_type == "OZON_COMMERCE"
