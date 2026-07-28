from dataclasses import replace
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.modules.billing.enums import AiLedgerEntryKind, StorageCategory
from app.modules.billing.repository import BillingRepository
from app.modules.billing.service import (
    AppendAiEntry,
    AppendStorageEntry,
    BillingIdempotencyConflict,
    BillingService,
)
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


def test_three_projections_are_independent_and_idempotent(
    billing_factory: sessionmaker[Session],
) -> None:
    with billing_factory.begin() as session:
        service = BillingService(session, BillingRepository(session))
        ai = AppendAiEntry(
            kind=AiLedgerEntryKind.ADJUSTMENT,
            amount_microunits=1_250_000,
            price_version="ai-v1",
            idempotency_key="ai-credit-1",
            reference_type="preview",
            reference_id="credit-1",
        )
        first = service.append_ai_entry(INTERNAL_ORGANIZATION_ID, ai)
        replay = service.append_ai_entry(INTERNAL_ORGANIZATION_ID, ai)
        assert replay.id == first.id
        service.append_storage_entry(
            INTERNAL_ORGANIZATION_ID,
            AppendStorageEntry(
                category=StorageCategory.ORIGINAL,
                byte_seconds=3_600,
                price_version="storage-v1",
                idempotency_key="storage-1",
                object_reference="organizations/org/original/a.jpg",
                recorded_at=datetime(2026, 7, 29, tzinfo=UTC),
            ),
        )
        overview = service.overview(INTERNAL_ORGANIZATION_ID)

    assert overview.subscription.amount_microunits == 0
    assert overview.ai_resource.balance_microunits == 1_250_000
    assert overview.storage_resource.total_byte_seconds == 3_600
    assert overview.billing_mode == "NON_PRODUCTION"


def test_reused_idempotency_key_rejects_different_payload(
    billing_factory: sessionmaker[Session],
) -> None:
    with billing_factory.begin() as session:
        service = BillingService(session, BillingRepository(session))
        base = AppendAiEntry(
            kind=AiLedgerEntryKind.RESERVE,
            amount_microunits=-100,
            price_version="ai-v1",
            idempotency_key="same-key",
            reference_type="generation",
            reference_id="job-1",
        )
        service.append_ai_entry(INTERNAL_ORGANIZATION_ID, base)
        with pytest.raises(BillingIdempotencyConflict):
            service.append_ai_entry(
                INTERNAL_ORGANIZATION_ID,
                replace(base, amount_microunits=-200),
            )
