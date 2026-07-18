from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.modules.accounts.models import Account, AuthSession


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

    def auth_session_by_digest(self, token_digest: str) -> AuthSession | None:
        statement = (
            select(AuthSession)
            .options(joinedload(AuthSession.account).joinedload(Account.roles))
            .where(AuthSession.token_digest == token_digest)
        )
        return self._session.execute(statement).unique().scalar_one_or_none()

    def revoke_auth_session(self, *, token_digest: str, revoked_at: datetime) -> None:
        auth_session = self.auth_session_by_digest(token_digest)
        if auth_session is None or auth_session.revoked_at is not None:
            return
        auth_session.revoked_at = revoked_at
        self._session.flush()
