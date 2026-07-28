import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.modules.billing.models import (
    AiLedgerEntry,
    AiWalletAccount,
    ImmutableLedgerEntry,
    ImmutablePriceSnapshot,
    OrganizationSubscription,
)
from app.modules.billing.enums import AiLedgerEntryKind
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


def test_ledger_rows_and_subscription_price_snapshot_are_immutable(
    billing_factory: sessionmaker[Session],
) -> None:
    with billing_factory.begin() as session:
        wallet_id = session.query(OrganizationSubscription).one().organization_id
        wallet = session.query(AiWalletAccount).one()
        entry = AiLedgerEntry(
            organization_id=INTERNAL_ORGANIZATION_ID,
            wallet_account_id=wallet.id,
            kind=AiLedgerEntryKind.ADJUSTMENT,
            amount_microunits=100,
            price_version="ai-v1",
            idempotency_key="immutable-entry",
            reference_type="test",
            reference_id=str(wallet_id),
        )
        session.add(entry)

    with billing_factory() as session:
        entry = session.query(AiLedgerEntry).one()
        entry.amount_microunits = 200
        with pytest.raises(ImmutableLedgerEntry):
            session.flush()
        session.rollback()

        subscription = session.query(OrganizationSubscription).one()
        subscription.price_version = "rewritten"
        with pytest.raises(ImmutablePriceSnapshot):
            session.flush()
