from __future__ import annotations

import hashlib
import ipaddress
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol, TypeVar

from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import AuthenticatedPrincipal, normalize_email
from app.modules.accounts.repository import AccountRepository

SESSION_TOKEN_BYTES = 32
SESSION_TTL_SECONDS = 43_200
EMAIL_LIMIT = 10
SOURCE_LIMIT = 5
WINDOW_SECONDS = 900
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
