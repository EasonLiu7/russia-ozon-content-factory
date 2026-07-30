from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.model_registry import register_models
from app.modules.operations.finance_sync import OzonFinanceSyncService
from app.modules.operations.models import PlatformCashFlow, PlatformFinanceTransaction
from app.modules.publication.ozon_provider import OzonFinanceSnapshot


class Client:
    def read_finance_snapshot(self, *, days: int = 30) -> OzonFinanceSnapshot:
        assert days == 30
        return OzonFinanceSnapshot(
            transactions=({
                "operation_id": 501,
                "posting": {"posting_number": "FBO-1"},
                "operation_type": "OperationAgentDeliveredToCustomer",
                "operation_type_name": "Sale",
                "type": "orders",
                "accruals_for_sale": 1990,
                "sale_commission": -298.5,
                "amount": 1500.25,
                "services": [{"name": "delivery", "price": -191.25}],
                "items": [{"sku": 1, "name": "Organizer"}],
                "operation_date": "2026-07-31T00:00:00Z",
            },),
            cash_flows=({
                "period": "2026-07",
                "currency": "RUB",
                "opening_balance": 100,
                "closing_balance": 1600.25,
                "income": 1990,
                "expense": -489.75,
            },),
            cash_flow_details=(),
        )


def test_finance_sync_preserves_income_fees_and_platform_net_result() -> None:
    register_models()
    engine = create_engine("sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    organization_id, space_id, store_id, account_id = (uuid4(), uuid4(), uuid4(), uuid4())
    service = OzonFinanceSyncService(
        sessions,
        organization_id=organization_id,
        business_space_id=space_id,
        store_id=store_id,
        client=Client(),
        clock=lambda: datetime(2026, 7, 31, 1, tzinfo=UTC),
    )
    result = service.sync(idempotency_key="finance-1", requested_by_account_id=account_id)
    replay = service.sync(idempotency_key="finance-1", requested_by_account_id=account_id)
    assert result.status == "SUCCEEDED"
    assert replay.run_id == result.run_id
    with sessions() as session:
        transaction = session.scalar(select(PlatformFinanceTransaction))
        cash_flow = session.scalar(select(PlatformCashFlow))
        assert transaction is not None and cash_flow is not None
        assert str(transaction.accruals_for_sale) == "1990.00"
        assert str(transaction.sale_commission) == "-298.50"
        assert str(transaction.amount) == "1500.25"
        assert str(cash_flow.closing_balance) == "1600.25"
    engine.dispose()
