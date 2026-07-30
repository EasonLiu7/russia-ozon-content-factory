from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.model_registry import register_models
from app.modules.operations.automation_suggestions import (
    decide_suggestion,
    generate_suggestions,
)
from app.modules.operations.models import (
    AutomationSuggestionDecision,
    PlatformSyncRun,
)


def test_approval_is_idempotent_audited_and_never_executes_external_write() -> None:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    organization_id, space_id, store_id, account_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    with Session(engine) as session:
        session.add(
            PlatformSyncRun(
                organization_id=organization_id,
                business_space_id=space_id,
                store_id=store_id,
                platform_code="OZON",
                resource_type="OZON_CATALOG",
                mode="READ_ONLY",
                status="FAILED",
                idempotency_key="sync-failed",
                started_at=datetime(2026, 7, 31, tzinfo=UTC),
            )
        )
        session.flush()
        suggestion = generate_suggestions(
            session,
            organization_id=organization_id,
            business_space_id=space_id,
        )[0]
        first = decide_suggestion(
            session,
            organization_id=organization_id,
            business_space_id=space_id,
            suggestion_id=suggestion.id,
            account_id=account_id,
            decision="APPROVE",
            reason="reviewed",
            idempotency_key="decision-1",
        )
        replay = decide_suggestion(
            session,
            organization_id=organization_id,
            business_space_id=space_id,
            suggestion_id=suggestion.id,
            account_id=account_id,
            decision="APPROVE",
            reason="reviewed",
            idempotency_key="decision-1",
        )
        session.commit()

        assert replay.id == first.id
        assert first.status == "APPROVED"
        assert first.external_write is False
        assert first.execution_enabled is False
        assert (
            session.scalar(
                select(func.count()).select_from(AutomationSuggestionDecision)
            )
            == 1
        )
        decision = session.scalar(select(AutomationSuggestionDecision))
        assert decision is not None and decision.external_write is False
    engine.dispose()
