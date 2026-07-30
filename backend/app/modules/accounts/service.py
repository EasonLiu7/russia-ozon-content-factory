from __future__ import annotations

import hashlib
import ipaddress
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol, TypeVar
from uuid import UUID, uuid4

from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import AuthenticatedPrincipal, PasswordService, normalize_email
from app.modules.accounts.models import Account, Role
from app.modules.accounts.repository import AccountRepository
from app.modules.audit.service import AuditEventDraft, AuditService

SESSION_TOKEN_BYTES = 32
SESSION_TTL_SECONDS = 43_200
EMAIL_LIMIT = 10
SOURCE_LIMIT = 5
WINDOW_SECONDS = 900
DUMMY_PASSWORD_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$hI/Z6DOKn0giH+a9T8SDYQ$Z7KveBrOb7b6v2jbHaFimniux7tMas2VRxenPcaXU4k"
)
RATE_LIMIT_INCREMENT_LUA = """
local value = redis.call("INCR", KEYS[1])
if value == 1 then
    redis.call("EXPIRE", KEYS[1], ARGV[1])
end
return value
"""
Value = TypeVar("Value")


@dataclass(frozen=True, slots=True)
class IssuedSession:
    raw_token: str
    created_at: datetime
    expires_at: datetime


class CredentialVerifier(Protocol):
    def verify(self, *, email: str, password: str) -> AuthenticatedPrincipal | None: ...


class SessionIssuer(Protocol):
    def issue(self, *, principal: AuthenticatedPrincipal) -> IssuedSession: ...

    def resolve(self, *, raw_token: str) -> AuthenticatedPrincipal | None: ...

    def revoke(self, *, raw_token: str) -> None: ...


class DatabaseSessionIssuer:
    def __init__(self, *, session: Session, ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        if ttl_seconds != SESSION_TTL_SECONDS:
            raise ValueError("session TTL must be exactly 43,200 seconds")
        self.session = session
        self._repository = AccountRepository(session)
        self._ttl = timedelta(seconds=ttl_seconds)

    @classmethod
    def from_settings(cls, *, session: Session, settings: Settings) -> DatabaseSessionIssuer:
        return cls(session=session, ttl_seconds=settings.session_ttl_seconds)

    @staticmethod
    def digest(raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode()).hexdigest()

    def issue(self, *, principal: AuthenticatedPrincipal) -> IssuedSession:
        created_at = datetime.now(UTC)
        raw_token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)
        expires_at = created_at + self._ttl
        self._repository.create_auth_session(
            account_id=principal.account_id,
            token_digest=self.digest(raw_token),
            created_at=created_at,
            expires_at=expires_at,
        )
        return IssuedSession(raw_token=raw_token, created_at=created_at, expires_at=expires_at)

    def resolve(self, *, raw_token: str) -> AuthenticatedPrincipal | None:
        auth_session = self._repository.auth_session_by_digest(self.digest(raw_token))
        if auth_session is None or auth_session.revoked_at is not None:
            return None
        if _utc(auth_session.expires_at) <= datetime.now(UTC):
            return None
        account = auth_session.account
        if not account.is_active:
            return None
        if account.password_changed_at is not None and _utc(auth_session.created_at) <= _utc(
            account.password_changed_at
        ):
            return None
        return account.to_principal()

    def revoke(self, *, raw_token: str) -> None:
        self._repository.revoke_auth_session(
            token_digest=self.digest(raw_token), revoked_at=datetime.now(UTC)
        )


class AccountAlreadyInitialized(RuntimeError):
    pass


class AuthenticationFailed(RuntimeError):
    def __init__(self) -> None:
        super().__init__("authentication failed")
        self.code = "AUTHENTICATION_FAILED"


class AuthenticationUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("authentication temporarily unavailable")
        self.code = "AUTHENTICATION_UNAVAILABLE"


class LoginRateLimited(RuntimeError):
    def __init__(self, retry_after_seconds: int = WINDOW_SECONDS) -> None:
        super().__init__("login rate limit exceeded")
        self.retry_after_seconds = retry_after_seconds


class OpsAccessDenied(RuntimeError):
    def __init__(self) -> None:
        super().__init__("ops access required")
        self.code = "OPS_ACCESS_REQUIRED"


class BootstrapService:
    """Creates or resets the sole owner within the caller's transaction."""

    def __init__(
        self,
        *,
        session: Session,
        account_repository: AccountRepository,
        password_service: PasswordService,
        audit_service: AuditService,
    ) -> None:
        self._session = session
        self._accounts = account_repository
        self._passwords = password_service
        self._audit = audit_service

    def create_owner(self, *, email: str, password: str) -> Account:
        self._lock_bootstrap_for_transaction()
        if self._accounts.count() != 0:
            raise AccountAlreadyInitialized("an owner account already exists")

        account = self._accounts.create_account(
            email_normalized=normalize_email(email),
            password_hash=self._passwords.hash(password),
            roles=tuple(Role),
        )
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=None,
                action="account.owner_bootstrapped",
                entity_type="account",
                entity_id=str(account.id),
                request_id=str(uuid4()),
                before=None,
                after={"roles": sorted(role.value for role in Role)},
                context={"roles": sorted(role.value for role in Role)},
            ),
        )
        self._session.flush()
        return account

    def reset_password(self, email: str, password: str) -> None:
        account = self._accounts.account_by_email(normalize_email(email))
        if account is None:
            raise AuthenticationFailed()

        changed_at = datetime.now(UTC)
        self._accounts.update_password(
            account=account, password_hash=self._passwords.hash(password), changed_at=changed_at
        )
        self._accounts.revoke_sessions_for_account(account_id=account.id, revoked_at=changed_at)
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=account.id,
                action="account.password_reset",
                entity_type="account",
                entity_id=str(account.id),
                request_id=str(uuid4()),
                before=None,
                after=None,
                context={},
            ),
        )
        self._session.flush()

    def ensure_ops_admin(self, *, email: str, password: str) -> Account:
        normalized_email = normalize_email(email)
        account = self._accounts.account_by_email(normalized_email)
        if account is None:
            account = self._accounts.create_account(
                email_normalized=normalized_email,
                password_hash=self._passwords.hash(password),
                roles=(),
                is_ops_admin=True,
            )
            action = "account.ops_admin_created"
        elif not account.is_ops_admin:
            account.is_ops_admin = True
            action = "account.ops_admin_access_granted"
        else:
            return account
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=account.id,
                action=action,
                entity_type="account",
                entity_id=str(account.id),
                request_id=str(uuid4()),
                before=None,
                after={"is_ops_admin": True},
                context={},
            ),
        )
        self._session.flush()
        return account

    def _lock_bootstrap_for_transaction(self) -> None:
        bind = self._session.get_bind()
        if bind.dialect.name == "postgresql":
            self._session.execute(text("SELECT pg_advisory_xact_lock(9021001)"))


class AuthenticationService:
    def __init__(
        self,
        *,
        session: Session,
        account_repository: AccountRepository,
        password_service: PasswordService,
        session_issuer: SessionIssuer,
        login_rate_limiter: LoginRateLimiter,
        audit_service: AuditService,
        required_capability: str | None = None,
    ) -> None:
        self._session = session
        self._accounts = account_repository
        self._passwords = password_service
        self._session_issuer = session_issuer
        self._rate_limiter = login_rate_limiter
        self._audit = audit_service
        self._required_capability = required_capability

    def login(
        self, email: str, password: str, source: str, *, request_id: str
    ) -> IssuedSession:
        normalized_email = self._normalizable_email(email)
        try:
            if self._rate_limiter.is_limited(email=normalized_email, source=source):
                raise LoginRateLimited()
        except LoginRateLimitUnavailable as error:
            raise AuthenticationUnavailable() from error

        account = self._accounts.account_by_email(normalized_email)
        password_hash = (
            account.password_hash
            if account is not None and account.is_active
            else DUMMY_PASSWORD_HASH
        )
        password_valid = self._passwords.verify(password, password_hash)
        if account is None or not account.is_active or not password_valid:
            self._record_failure(
                email=normalized_email,
                source=source,
                account=account,
                request_id=request_id,
            )
            raise AuthenticationFailed()

        if self._required_capability is not None and not account.can(
            self._required_capability
        ):
            self._audit.append(
                self._session,
                AuditEventDraft(
                    actor_id=account.id,
                    action="authentication.login_denied",
                    entity_type="account",
                    entity_id=str(account.id),
                    request_id=request_id,
                    before=None,
                    after=None,
                    context={"required_capability": self._required_capability},
                ),
            )
            self._session.flush()
            raise OpsAccessDenied()

        try:
            self._rate_limiter.record_success(email=normalized_email)
        except LoginRateLimitUnavailable as error:
            raise AuthenticationUnavailable() from error

        issued = self._session_issuer.issue(principal=account.to_principal())
        self._append_login_audit(
            action="authentication.login_succeeded",
            account=account,
            source=source,
            request_id=request_id,
        )
        self._session.flush()
        return issued

    def logout(self, raw_token: str, *, request_id: str) -> None:
        principal = self._session_issuer.resolve(raw_token=raw_token)
        self._session_issuer.revoke(raw_token=raw_token)
        if principal is None:
            return
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=principal.account_id,
                action="authentication.logout",
                entity_type="account",
                entity_id=str(principal.account_id),
                request_id=request_id,
                before=None,
                after=None,
                context={},
            ),
        )
        self._session.flush()

    def _record_failure(
        self,
        *,
        email: str,
        source: str,
        account: Account | None,
        request_id: str,
    ) -> None:
        try:
            self._rate_limiter.record_failure(email=email, source=source)
        except LoginRateLimitUnavailable as error:
            raise AuthenticationUnavailable() from error
        self._append_login_audit(
            action="authentication.login_failed",
            account=account,
            source=source,
            request_id=request_id,
        )
        self._session.flush()

    def _append_login_audit(
        self,
        *,
        action: str,
        account: Account | None,
        source: str,
        request_id: str,
    ) -> None:
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=account.id if account is not None else None,
                action=action,
                entity_type="account",
                entity_id=str(account.id) if account is not None else "unknown",
                request_id=request_id,
                before=None,
                after=None,
                context={"source": source},
            ),
        )

    @staticmethod
    def _normalizable_email(email: str) -> str:
        try:
            return normalize_email(email)
        except ValueError:
            return "invalid@example.invalid"


class CurrentPasswordInvalid(RuntimeError):
    code = "CURRENT_PASSWORD_INVALID"


class AccountSecurityService:
    def __init__(
        self,
        *,
        session: Session,
        account_repository: AccountRepository,
        password_service: PasswordService,
        audit_service: AuditService,
    ) -> None:
        self._session = session
        self._accounts = account_repository
        self._passwords = password_service
        self._audit = audit_service

    def change_password(
        self,
        *,
        account_id: UUID,
        current_password: str,
        new_password: str,
        request_id: str,
    ) -> None:
        account = self._accounts.account_by_id(account_id)
        if account is None or not self._passwords.verify(
            current_password, account.password_hash
        ):
            raise CurrentPasswordInvalid()
        changed_at = datetime.now(UTC)
        self._accounts.update_password(
            account=account,
            password_hash=self._passwords.hash(new_password),
            changed_at=changed_at,
        )
        self._accounts.revoke_sessions_for_account(
            account_id=account.id, revoked_at=changed_at
        )
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=account.id,
                action="account.password_changed",
                entity_type="account",
                entity_id=str(account.id),
                request_id=request_id,
                before=None,
                after=None,
                context={},
            ),
        )
        self._session.flush()


class LoginRateLimitUnavailable(RuntimeError):
    pass


class LoginRateLimiter(Protocol):
    def record_failure(self, *, email: str, source: str) -> None: ...

    def record_success(self, *, email: str) -> None: ...

    def is_limited(self, *, email: str, source: str) -> bool: ...


class RedisClient(Protocol):
    def eval(self, script: str, numkeys: int, *keys_and_args: str | int) -> int: ...

    def get(self, key: str) -> bytes | str | int | None: ...

    def delete(self, key: str) -> int: ...


class RedisLoginRateLimiter:
    def __init__(self, *, redis_client: RedisClient) -> None:
        self._redis = redis_client

    def record_failure(self, *, email: str, source: str) -> None:
        self._increment(self._email_key(email))
        self._increment(self._source_key(source))

    def record_success(self, *, email: str) -> None:
        self._run(lambda: self._redis.delete(self._email_key(email)))

    def is_limited(self, *, email: str, source: str) -> bool:
        return self.is_email_limited(email) or self._count(self._source_key(source)) >= SOURCE_LIMIT

    def is_email_limited(self, email: str) -> bool:
        return self._count(self._email_key(email)) >= EMAIL_LIMIT

    def _increment(self, key: str) -> int:
        return self._run(
            lambda: self._redis.eval(RATE_LIMIT_INCREMENT_LUA, 1, key, WINDOW_SECONDS)
        )

    def _count(self, key: str) -> int:
        value = self._run(lambda: self._redis.get(key))
        return int(value) if value is not None else 0

    def _run(self, operation: Callable[[], Value]) -> Value:
        try:
            return operation()
        except RedisError as error:
            raise LoginRateLimitUnavailable("login rate limiting is temporarily unavailable") from error

    @staticmethod
    def _email_key(email: str) -> str:
        email_digest = hashlib.sha256(normalize_email(email).encode()).hexdigest()
        return f"auth:login-failure:email:{email_digest}"

    @staticmethod
    def _source_key(source: str) -> str:
        normalized_source = str(ipaddress.ip_address(source))
        return f"auth:login-failure:source:{normalized_source}"


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
