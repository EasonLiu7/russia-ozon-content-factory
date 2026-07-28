from typing import cast
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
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
from app.modules.tenancy.models import (
    BusinessSpace,
    Organization,
    OrganizationMembership,
    OrganizationRole,
)
from tests.tenancy.helpers import install_tenant_override


def test_member_management_never_exposes_digest_or_allows_owner_freeze() -> None:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    owner_id = uuid4()
    member_id = uuid4()
    with factory.begin() as session:
        session.add_all(
            [
                Account(
                    id=owner_id,
                    email_normalized="owner@example.test",
                    password_hash="test-only",
                ),
                Account(
                    id=member_id,
                    email_normalized="member@example.test",
                    password_hash="test-only",
                ),
                Organization(
                    id=INTERNAL_ORGANIZATION_ID,
                    name="光序测试组织",
                    slug="guangxu-internal",
                    is_internal=True,
                ),
                BusinessSpace(
                    id=INTERNAL_BUSINESS_SPACE_ID,
                    organization_id=INTERNAL_ORGANIZATION_ID,
                    name="俄罗斯 / Ozon",
                    slug="ru-ozon",
                    platform_code="OZON",
                ),
                OrganizationMembership(
                    organization_id=INTERNAL_ORGANIZATION_ID,
                    account_id=owner_id,
                    role=OrganizationRole.OWNER,
                ),
                OrganizationMembership(
                    organization_id=INTERNAL_ORGANIZATION_ID,
                    account_id=member_id,
                    role=OrganizationRole.OPERATOR,
                ),
            ]
        )
    principal = AuthenticatedPrincipal(
        account_id=owner_id,
        email_normalized="owner@example.test",
        roles=frozenset(),
        capabilities=frozenset({"member:manage"}),
    )
    settings = Settings(_env_file=None)
    app = create_app(
        settings=settings,
        container=AppContainer(
            settings=settings,
            session_factory=factory,
            redis_client=cast(object, object()),
        ),
    )
    app.dependency_overrides[get_current_principal] = lambda: principal
    install_tenant_override(
        app,
        app.dependency_overrides[get_current_principal],
    )

    with TestClient(app) as client:
        members = client.get("/api/v1/organizations/current/members")
        invitation = client.post(
            "/api/v1/organizations/current/invitations",
            headers={"Origin": "http://127.0.0.1:5173"},
            json={"email": "new.member@example.test", "role": "reviewer"},
        )
        listed = client.get("/api/v1/organizations/current/invitations")
        frozen = client.patch(
            f"/api/v1/organizations/current/members/{member_id}",
            headers={"Origin": "http://127.0.0.1:5173"},
            json={"status": "frozen"},
        )
        owner_freeze = client.patch(
            f"/api/v1/organizations/current/members/{owner_id}",
            headers={"Origin": "http://127.0.0.1:5173"},
            json={"status": "frozen"},
        )

    assert members.status_code == 200
    assert [item["email"] for item in members.json()] == [
        "member@example.test",
        "owner@example.test",
    ]
    assert invitation.status_code == 201
    assert invitation.json()["invitation_token"]
    assert "token_digest" not in invitation.json()
    assert "invitation_token" not in listed.json()[0]
    assert frozen.status_code == 200
    assert frozen.json()["status"] == "frozen"
    assert owner_freeze.status_code == 404
