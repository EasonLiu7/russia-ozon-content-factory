import pytest

from app.core.security import PasswordService
from app.modules.accounts.models import Account, Role
from app.modules.accounts.repository import AccountRepository
from app.modules.accounts.service import AccountAlreadyInitialized, BootstrapService, DatabaseSessionIssuer
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import AuditService


@pytest.fixture()
def account_repository(session) -> AccountRepository:
    return AccountRepository(session)


@pytest.fixture()
def bootstrap_service(session, account_repository: AccountRepository) -> BootstrapService:
    return BootstrapService(
        session=session,
        account_repository=account_repository,
        password_service=PasswordService(),
        audit_service=AuditService(),
    )


@pytest.fixture()
def session_issuer(session) -> DatabaseSessionIssuer:
    return DatabaseSessionIssuer(session=session)


def test_bootstrap_creates_one_owner_with_all_roles(
    bootstrap_service: BootstrapService, account_repository: AccountRepository
) -> None:
    account = bootstrap_service.create_owner(
        email="owner@example.com", password="足够长的主管理账号口令 2026"
    )

    assert {item.role.value for item in account.roles} == {role.value for role in Role}
    assert account_repository.count() == 1


def test_second_bootstrap_is_rejected_without_mutation(
    bootstrap_service: BootstrapService, account_repository: AccountRepository
) -> None:
    bootstrap_service.create_owner(
        email="owner@example.com", password="足够长的主管理账号口令 2026"
    )

    with pytest.raises(AccountAlreadyInitialized):
        bootstrap_service.create_owner(
            email="second@example.com", password="另一个足够长的安全口令 2026"
        )

    assert account_repository.count() == 1


def test_bootstrap_appends_a_redacted_audit_event(bootstrap_service: BootstrapService, session) -> None:
    account = bootstrap_service.create_owner(
        email="owner@example.com", password="足够长的主管理账号口令 2026"
    )

    event = session.query(AuditEvent).one()
    assert event.action == "account.owner_bootstrapped"
    assert event.entity_id == str(account.id)
    assert event.actor_id is None
    assert event.context == {"roles": ["operator", "publisher", "reviewer"]}
    assert "password" not in str(event.context).casefold()


def test_reset_password_revokes_all_existing_sessions_and_appends_audit_event(
    bootstrap_service: BootstrapService, session_issuer, session
) -> None:
    owner = bootstrap_service.create_owner(
        email="owner@example.com", password="足够长的主管理账号口令 2026"
    )
    first = session_issuer.issue(principal=owner.to_principal())
    second = session_issuer.issue(principal=owner.to_principal())

    bootstrap_service.reset_password(
        owner.email_normalized, "重置后的足够长安全口令 2026"
    )

    assert session_issuer.resolve(raw_token=first.raw_token) is None
    assert session_issuer.resolve(raw_token=second.raw_token) is None
    assert [event.action for event in session.query(AuditEvent).all()] == [
        "account.owner_bootstrapped",
        "account.password_reset",
    ]
    assert session.query(Account).one().password_changed_at is not None


def test_ensure_ops_admin_creates_a_separate_idempotent_system_account(
    bootstrap_service: BootstrapService, session
) -> None:
    bootstrap_service.create_owner(
        email="owner@example.com", password="足够长的主管理账号口令 2026"
    )

    created = bootstrap_service.ensure_ops_admin(
        email="ops@yesri.fun", password="TestOpsPassword12"
    )
    original_password_hash = created.password_hash
    repeated = bootstrap_service.ensure_ops_admin(
        email="ops@yesri.fun", password="DifferentTestPass12"
    )

    assert created.id == repeated.id
    assert repeated.password_hash == original_password_hash
    assert created.is_ops_admin is True
    assert created.roles == []
    assert session.query(Account).count() == 2
    assert [
        event.action
        for event in session.query(AuditEvent)
        .filter(AuditEvent.action.like("account.ops_admin_%"))
        .all()
    ] == ["account.ops_admin_created"]
