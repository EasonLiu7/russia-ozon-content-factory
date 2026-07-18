from datetime import UTC, datetime, timedelta

import pytest

from app.modules.accounts.models import Account, AccountRole, AuthSession, Role
from app.modules.accounts.service import DatabaseSessionIssuer


def _account() -> Account:
    account = Account(email_normalized="owner@example.com", password_hash="not-a-real-hash")
    account.roles = [AccountRole(role=role) for role in Role]
    return account


@pytest.fixture()
def account(session) -> Account:
    value = _account()
    session.add(value)
    session.flush()
    return value


@pytest.fixture()
def session_issuer(session) -> DatabaseSessionIssuer:
    return DatabaseSessionIssuer(session=session, ttl_seconds=43_200)


def test_raw_session_token_is_never_persisted(session, account: Account) -> None:
    issuer = DatabaseSessionIssuer(session=session, ttl_seconds=43_200)

    issued = issuer.issue(principal=account.to_principal())

    stored = session.query(AuthSession).one()
    assert len(issued.raw_token) >= 43
    assert issued.raw_token not in stored.token_digest
    assert stored.token_digest == issuer.digest(issued.raw_token)
    assert stored.expires_at.replace(tzinfo=UTC) > datetime.now(UTC)
    assert issued.expires_at - issued.created_at == timedelta(seconds=43_200)


def test_session_issuer_rejects_any_ttl_other_than_twelve_hours(session) -> None:
    with pytest.raises(ValueError, match="exactly 43,200"):
        DatabaseSessionIssuer(session=session, ttl_seconds=3_600)


def test_logout_revokes_session_immediately(
    session_issuer: DatabaseSessionIssuer, account: Account
) -> None:
    principal = account.to_principal()
    issued = session_issuer.issue(principal=principal)

    assert session_issuer.resolve(raw_token=issued.raw_token) == principal

    session_issuer.revoke(raw_token=issued.raw_token)

    assert session_issuer.resolve(raw_token=issued.raw_token) is None


def test_expired_session_is_invalid(session_issuer: DatabaseSessionIssuer, account: Account) -> None:
    issued = session_issuer.issue(principal=account.to_principal())
    stored = session_issuer.session.query(AuthSession).one()
    stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    session_issuer.session.flush()

    assert session_issuer.resolve(raw_token=issued.raw_token) is None


def test_session_created_before_password_change_is_invalid(
    session_issuer: DatabaseSessionIssuer, account: Account
) -> None:
    issued = session_issuer.issue(principal=account.to_principal())
    account.password_changed_at = issued.created_at
    session_issuer.session.flush()

    assert session_issuer.resolve(raw_token=issued.raw_token) is None


def test_inactive_account_session_is_invalid(
    session_issuer: DatabaseSessionIssuer, account: Account
) -> None:
    issued = session_issuer.issue(principal=account.to_principal())
    account.is_active = False
    session_issuer.session.flush()

    assert session_issuer.resolve(raw_token=issued.raw_token) is None
