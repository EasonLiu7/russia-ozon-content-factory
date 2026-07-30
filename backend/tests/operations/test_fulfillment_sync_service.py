from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.model_registry import register_models
from app.modules.operations.fulfillment_sync import OzonFulfillmentSyncService
from app.modules.operations.models import PlatformOrder, PlatformReturnCase
from app.modules.publication.ozon_provider import OzonFulfillmentSnapshot
from app.modules.tenancy.constants import (
    INTERNAL_BUSINESS_SPACE_ID,
    INTERNAL_ORGANIZATION_ID,
)

ACCOUNT_ID = UUID(int=901)
STORE_ID = UUID(int=902)


class FakeClient:
    def read_fulfillment_snapshot(self, *, days: int = 30) -> OzonFulfillmentSnapshot:
        assert days == 30
        return OzonFulfillmentSnapshot(
            fbs_postings=({
                "posting_number": "FBS-1",
                "order_id": 1001,
                "status": "cancelled",
                "substatus": "posting_canceled",
                "cancellation": {"cancel_reason": "buyer cancelled"},
                "products": [{"sku": 11, "quantity": 1}],
                "financial_data": [{"product_id": 11, "price": 999}],
                "in_process_at": "2026-07-30T10:00:00Z",
            },),
            fbo_postings=({
                "posting_number": "FBO-1",
                "order_id": 1002,
                "status": "delivered",
                "products": [{"sku": 12, "quantity": 2}],
                "delivered_at": "2026-07-31T10:00:00Z",
            },),
            returns=({
                "id": 701,
                "posting_number": "FBO-1",
                "status": "returned",
                "reason": "damaged",
                "refund_amount": {"value": "998.50", "currency": "RUB"},
                "return_date": "2026-07-31T12:00:00Z",
            },),
        )


def test_fulfillment_sync_is_tenant_scoped_normalized_and_idempotent() -> None:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    service = OzonFulfillmentSyncService(
        factory,
        organization_id=INTERNAL_ORGANIZATION_ID,
        business_space_id=INTERNAL_BUSINESS_SPACE_ID,
        store_id=STORE_ID,
        client=FakeClient(),
        clock=lambda: datetime(2026, 7, 31, 13, tzinfo=UTC),
    )

    first = service.sync(idempotency_key="fulfillment-1", requested_by_account_id=ACCOUNT_ID)
    second = service.sync(idempotency_key="fulfillment-1", requested_by_account_id=ACCOUNT_ID)

    assert first.status == "SUCCEEDED"
    assert second.run_id == first.run_id
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(PlatformOrder)) == 2
        returned = session.scalar(select(PlatformReturnCase))
        assert returned is not None
        assert str(returned.refund_amount) == "998.50"
        assert returned.return_reason == "damaged"
        cancelled = session.scalar(
            select(PlatformOrder).where(PlatformOrder.external_posting_number == "FBS-1")
        )
        assert cancelled is not None
        assert cancelled.cancellation_reason == "buyer cancelled"
    engine.dispose()
