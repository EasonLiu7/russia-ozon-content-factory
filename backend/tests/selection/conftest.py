from __future__ import annotations

from collections.abc import Iterator
from typing import cast
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.container import AppContainer
from app.core.database import Base
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.model_registry import register_models
from app.modules.accounts.models import Account
from app.modules.accounts.router import get_current_principal
from app.modules.tenancy.constants import (
    INTERNAL_BUSINESS_SPACE_ID,
    INTERNAL_ORGANIZATION_ID,
)
from app.modules.tenancy.dependencies import require_tenant_context
from app.modules.tenancy.service import TenantContext


ACCOUNT_ID = UUID("00000000-0000-0000-0000-000000009501")
ORGANIZATION_ID = INTERNAL_ORGANIZATION_ID
BUSINESS_SPACE_ID = INTERNAL_BUSINESS_SPACE_ID
OTHER_ORGANIZATION_ID = UUID("00000000-0000-0000-0000-000000009502")
OTHER_BUSINESS_SPACE_ID = UUID("00000000-0000-0000-0000-000000009503")
ORIGIN = "http://127.0.0.1:5173"


@pytest.fixture()
def client(test_settings) -> Iterator[TestClient]:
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
            Account(
                id=ACCOUNT_ID,
                email_normalized="selection@example.test",
                password_hash="hash",
            )
        )

    app = create_app(
        settings=test_settings,
        container=AppContainer(
            settings=test_settings,
            session_factory=factory,
            redis_client=cast(object, object()),
        ),
    )
    principal = AuthenticatedPrincipal(
        account_id=ACCOUNT_ID,
        email_normalized="selection@example.test",
        roles=frozenset({"owner"}),
        capabilities=frozenset({"product:read", "sku:configure"}),
    )
    active_context = {
        "value": TenantContext(
            account_id=ACCOUNT_ID,
            organization_id=ORGANIZATION_ID,
            business_space_id=BUSINESS_SPACE_ID,
            capabilities=principal.capabilities,
        )
    }
    app.dependency_overrides[get_current_principal] = lambda: principal
    app.dependency_overrides[require_tenant_context] = lambda: active_context["value"]
    app.state.test_session_factory = factory
    app.state.test_tenant_context = active_context
    try:
        yield TestClient(app)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def project_payload() -> dict[str, object]:
    return {
        "name": "Ozon confirmed-source selection",
        "target_market": "RU",
        "target_platform": "OZON",
        "presets": ["DATA_COMPLETENESS"],
        "conditions": {"source_platform": "1688", "confirmed_only": True},
        "gates": {"minimum_score": 70},
    }
