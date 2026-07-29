from typing import cast
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.container import AppContainer
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.modules.accounts.router import get_current_principal
from app.modules.billing.models import AiLedgerEntry, StorageLedgerEntry
from tests.tenancy.helpers import install_tenant_override


def test_overview_is_tenant_scoped_read_only_and_non_production(
    billing_factory: sessionmaker[Session],
) -> None:
    principal = AuthenticatedPrincipal(
        account_id=uuid4(),
        email_normalized="owner@example.test",
        roles=frozenset(),
        capabilities=frozenset(),
    )
    settings = Settings(_env_file=None)
    app = create_app(
        settings=settings,
        container=AppContainer(
            settings=settings,
            session_factory=billing_factory,
            redis_client=cast(object, object()),
        ),
    )
    app.dependency_overrides[get_current_principal] = lambda: principal
    install_tenant_override(
        app,
        app.dependency_overrides[get_current_principal],
    )
    with billing_factory() as session:
        before = _entry_count(session)
    with TestClient(app) as client:
        response = client.get("/api/v1/billing/overview")
    with billing_factory() as session:
        after = _entry_count(session)

    assert response.status_code == 200
    assert response.json()["billing_mode"] == "NON_PRODUCTION"
    assert response.json()["subscription"]["plan_code"] == "internal-preview"
    assert before == after == 0


def test_plan_catalog_reserves_checkout_without_enabling_payment(
    billing_factory: sessionmaker[Session],
) -> None:
    principal = AuthenticatedPrincipal(
        account_id=uuid4(),
        email_normalized="owner@example.test",
        roles=frozenset(),
        capabilities=frozenset(),
    )
    settings = Settings(_env_file=None)
    app = create_app(
        settings=settings,
        container=AppContainer(
            settings=settings,
            session_factory=billing_factory,
            redis_client=cast(object, object()),
        ),
    )
    app.dependency_overrides[get_current_principal] = lambda: principal
    install_tenant_override(app, lambda: principal)

    with TestClient(app) as client:
        response = client.get("/api/v1/billing/plans")

    assert response.status_code == 200
    assert response.json()["payment_enabled"] is False
    assert response.json()["ai_usage_included"] is False
    assert response.json()["storage_usage_included"] is False
    assert [plan["monthly_price_cny"] for plan in response.json()["plans"]] == [
        299,
        699,
        1499,
    ]


def _entry_count(session: Session) -> int:
    return int(session.scalar(select(func.count()).select_from(AiLedgerEntry)) or 0) + int(
        session.scalar(select(func.count()).select_from(StorageLedgerEntry)) or 0
    )
