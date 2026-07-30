from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.modules.accounts.models import Account, AccountRole, AuthSession, Role
from app.modules.tenancy.models import Organization, OrganizationMembership


class AccountRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_auth_session(
        self,
        *,
        account_id: UUID,
        token_digest: str,
        created_at: datetime,
        expires_at: datetime,
    ) -> AuthSession:
        auth_session = AuthSession(
            account_id=account_id,
            token_digest=token_digest,
            created_at=created_at,
            expires_at=expires_at,
        )
        self._session.add(auth_session)
        self._session.flush()
        return auth_session

    def count(self) -> int:
        return int(self._session.scalar(select(func.count()).select_from(Account)) or 0)

    def account_by_email(self, email_normalized: str) -> Account | None:
        statement = (
            select(Account)
            .options(
                joinedload(Account.roles),
                joinedload(Account.organization_memberships)
                .joinedload(OrganizationMembership.organization)
                .joinedload(Organization.business_spaces),
            )
            .where(Account.email_normalized == email_normalized)
        )
        return self._session.execute(statement).unique().scalar_one_or_none()

    def account_by_id(self, account_id: UUID) -> Account | None:
        statement = (
            select(Account)
            .options(joinedload(Account.roles))
            .where(Account.id == account_id)
        )
        return self._session.execute(statement).unique().scalar_one_or_none()

    def create_account(
        self,
        *,
        email_normalized: str,
        password_hash: str,
        roles: tuple[Role, ...],
        is_ops_admin: bool = False,
    ) -> Account:
        account = Account(
            email_normalized=email_normalized,
            password_hash=password_hash,
            is_ops_admin=is_ops_admin,
        )
        account.roles = [AccountRole(role=role) for role in roles]
        self._session.add(account)
        self._session.flush()
        return account

    def update_password(self, *, account: Account, password_hash: str, changed_at: datetime) -> None:
        account.password_hash = password_hash
        account.password_changed_at = changed_at
        self._session.flush()

    def revoke_sessions_for_account(self, *, account_id: UUID, revoked_at: datetime) -> None:
        self._session.execute(
            update(AuthSession)
            .where(AuthSession.account_id == account_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=revoked_at)
        )
        self._session.flush()

    def auth_session_by_digest(self, token_digest: str) -> AuthSession | None:
        statement = (
            select(AuthSession)
            .options(
                joinedload(AuthSession.account).joinedload(Account.roles),
                joinedload(AuthSession.account)
                .joinedload(Account.organization_memberships)
                .joinedload(OrganizationMembership.organization)
                .joinedload(Organization.business_spaces),
            )
            .where(AuthSession.token_digest == token_digest)
        )
        return self._session.execute(statement).unique().scalar_one_or_none()

    def revoke_auth_session(self, *, token_digest: str, revoked_at: datetime) -> None:
        auth_session = self.auth_session_by_digest(token_digest)
        if auth_session is None or auth_session.revoked_at is not None:
            return
        auth_session.revoked_at = revoked_at
        self._session.flush()
