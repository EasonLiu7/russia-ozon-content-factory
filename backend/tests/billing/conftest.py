from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.model_registry import register_models
from app.modules.billing.enums import SubscriptionStatus
from app.modules.billing.models import AiWalletAccount, OrganizationSubscription
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID
from app.modules.tenancy.models import Organization


@pytest.fixture()
def billing_factory() -> Iterator[sessionmaker[Session]]:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory.begin() as session:
        session.add(
            Organization(
                id=INTERNAL_ORGANIZATION_ID,
                name="光序测试组织",
                slug="guangxu-internal",
                is_internal=True,
            )
        )
        session.add(
            OrganizationSubscription(
                organization_id=INTERNAL_ORGANIZATION_ID,
                plan_code="internal-preview",
                status=SubscriptionStatus.ACTIVE,
                price_version="preview-v1",
                amount_microunits=0,
                currency="USD",
                current_period_started_at=datetime(2026, 7, 1, tzinfo=UTC),
                current_period_ends_at=datetime(2099, 12, 31, tzinfo=UTC),
            )
        )
        session.add(
            AiWalletAccount(
                organization_id=INTERNAL_ORGANIZATION_ID,
                currency="USD",
            )
        )
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()
