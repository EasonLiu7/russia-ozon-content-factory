from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.model_registry import register_models
from app.modules.operations.insight_sync import OzonInsightSyncService
from app.modules.operations.models import PlatformInsightObservation
from app.modules.publication.ozon_provider import OzonInsightSnapshot


class Client:
    def read_insight_snapshot(self, *, days: int = 30) -> OzonInsightSnapshot:
        assert days == 30
        return OzonInsightSnapshot(
            observations=(
                {
                    "source_type": "STORE_HEALTH",
                    "external_key": "quality",
                    "label": "Service quality",
                    "status": "GREEN",
                    "numeric_value": "98.5",
                    "details": {"rating": 98.5},
                },
            ),
            availability={
                "STORE_HEALTH": "AVAILABLE",
                "REVIEWS": "REQUIRES_SUBSCRIPTION",
                "ADVERTISING": "SEPARATE_AUTH_REQUIRED",
            },
        )


def test_insight_sync_persists_real_records_and_explicit_capability_gaps() -> None:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    organization_id, space_id, store_id, account_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    service = OzonInsightSyncService(
        sessions,
        organization_id=organization_id,
        business_space_id=space_id,
        store_id=store_id,
        client=Client(),
        clock=lambda: datetime(2026, 7, 31, 2, tzinfo=UTC),
    )

    first = service.sync(idempotency_key="insight-1", requested_by_account_id=account_id)
    replay = service.sync(idempotency_key="insight-1", requested_by_account_id=account_id)

    assert first.status == "SUCCEEDED"
    assert replay.run_id == first.run_id
    with sessions() as session:
        rows = session.scalars(select(PlatformInsightObservation)).all()
        assert len(rows) == 4
        assert any(row.numeric_value == 98.5 for row in rows)
        assert any(
            row.source_type == "AVAILABILITY"
            and row.status == "REQUIRES_SUBSCRIPTION"
            for row in rows
        )
    engine.dispose()
