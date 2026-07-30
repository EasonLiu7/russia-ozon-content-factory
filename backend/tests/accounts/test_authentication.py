from dataclasses import dataclass, field

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.security import PasswordService
from app.modules.accounts.models import Account, AccountRole, Role
from app.modules.accounts.repository import AccountRepository
from app.modules.accounts.service import (
    DUMMY_PASSWORD_HASH,
    AuthenticationFailed,
    AuthenticationService,
    AuthenticationUnavailable,
    DatabaseSessionIssuer,
    OpsAccessDenied,
    RedisLoginRateLimiter,
)
from app.modules.audit.service import AuditService


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}

    def eval(self, _script: str, _numkeys: int, key: str, _ttl: int) -> int:
        self.values[key] = self.values.get(key, 0) + 1
        return self.values[key]

    def get(self, key: str) -> int | None:
        return self.values.get(key)

    def delete(self, key: str) -> int:
        return int(self.values.pop(key, None) is not None)


class UnavailableRedis(FakeRedis):
    def get(self, key: str) -> int | None:
        raise RedisConnectionError("unavailable")


@dataclass
class CountingPasswordService:
    delegate: PasswordService
    verify_calls: int = 0
    verified_hashes: list[str] = field(default_factory=list)

    def hash(self, raw: str) -> str:
        return self.delegate.hash(raw)

    def verify(self, raw: str, encoded: str) -> bool:
        self.verify_calls += 1
        self.verified_hashes.append(encoded)
        return self.delegate.verify(raw, encoded)


@pytest.fixture()
def owner(session) -> Account:
    password_service = PasswordService()
    value = Account(
        email_normalized="owner@example.com",
        password_hash=password_service.hash("足够长的主管理账号口令 2026"),
    )
    value.roles = [AccountRole(role=role) for role in Role]
    session.add(value)
    session.flush()
    return value


@pytest.fixture()
def session_issuer(session) -> DatabaseSessionIssuer:
    return DatabaseSessionIssuer(session=session)


@pytest.fixture()
def authentication_service(session, session_issuer: DatabaseSessionIssuer) -> AuthenticationService:
    return AuthenticationService(
        session=session,
        account_repository=AccountRepository(session),
        password_service=PasswordService(),
        session_issuer=session_issuer,
        login_rate_limiter=RedisLoginRateLimiter(redis_client=FakeRedis()),
        audit_service=AuditService(),
    )


def test_unknown_account_and_wrong_password_have_same_error(
    authentication_service: AuthenticationService, owner: Account
) -> None:
    with pytest.raises(AuthenticationFailed) as unknown:
        authentication_service.login(
            "missing@example.com",
            "错误但足够长的登录口令",
            "203.0.113.10",
            request_id="unknown-login",
        )
    with pytest.raises(AuthenticationFailed) as wrong:
        authentication_service.login(
            owner.email_normalized,
            "错误但足够长的登录口令",
            "203.0.113.11",
            request_id="wrong-login",
        )

    assert unknown.value.code == wrong.value.code == "AUTHENTICATION_FAILED"


def test_successful_login_issues_session_and_clears_email_failure_counter(
    session, session_issuer: DatabaseSessionIssuer, owner: Account
) -> None:
    password_service = CountingPasswordService(PasswordService())
    service = AuthenticationService(
        session=session,
        account_repository=AccountRepository(session),
        password_service=password_service,
        session_issuer=session_issuer,
        login_rate_limiter=RedisLoginRateLimiter(redis_client=FakeRedis()),
        audit_service=AuditService(),
    )

    issued = service.login(
        owner.email_normalized,
        "足够长的主管理账号口令 2026",
        "203.0.113.10",
        request_id="successful-login",
    )

    assert issued.expires_at > issued.created_at
    assert password_service.verify_calls == 1
    assert password_service.verified_hashes == [owner.password_hash]
    assert session_issuer.resolve(raw_token=issued.raw_token) == owner.to_principal()


@pytest.mark.parametrize("failure_kind", ["unknown", "inactive", "wrong_password"])
def test_each_failed_authentication_path_verifies_exactly_once(
    session, session_issuer: DatabaseSessionIssuer, owner: Account, failure_kind: str
) -> None:
    password_service = CountingPasswordService(PasswordService())
    service = AuthenticationService(
        session=session,
        account_repository=AccountRepository(session),
        password_service=password_service,
        session_issuer=session_issuer,
        login_rate_limiter=RedisLoginRateLimiter(redis_client=FakeRedis()),
        audit_service=AuditService(),
    )
    email = owner.email_normalized
    password = "足够长的主管理账号口令 2026"
    if failure_kind == "unknown":
        email = "missing@example.com"
    elif failure_kind == "inactive":
        owner.is_active = False
    else:
        password = "错误但足够长的登录口令"

    with pytest.raises(AuthenticationFailed) as failure:
        service.login(email, password, "203.0.113.10", request_id="failed-login")

    assert failure.value.code == "AUTHENTICATION_FAILED"
    assert password_service.verify_calls == 1
    expected_hash = (
        owner.password_hash if failure_kind == "wrong_password" else DUMMY_PASSWORD_HASH
    )
    assert password_service.verified_hashes == [expected_hash]


def test_unavailable_rate_limiter_fails_closed_before_password_verification(session, owner: Account) -> None:
    password_service = CountingPasswordService(PasswordService())
    service = AuthenticationService(
        session=session,
        account_repository=AccountRepository(session),
        password_service=password_service,
        session_issuer=DatabaseSessionIssuer(session=session),
        login_rate_limiter=RedisLoginRateLimiter(redis_client=UnavailableRedis()),
        audit_service=AuditService(),
    )

    with pytest.raises(AuthenticationUnavailable) as unavailable:
        service.login(
            owner.email_normalized,
            "足够长的主管理账号口令 2026",
            "203.0.113.10",
            request_id="unavailable-login",
        )

    assert unavailable.value.code == "AUTHENTICATION_UNAVAILABLE"
    assert password_service.verify_calls == 0


def test_logout_revokes_the_issued_session(
    authentication_service: AuthenticationService, session_issuer: DatabaseSessionIssuer, owner: Account
) -> None:
    issued = authentication_service.login(
        owner.email_normalized,
        "足够长的主管理账号口令 2026",
        "203.0.113.10",
        request_id="logout-login",
    )

    authentication_service.logout(issued.raw_token, request_id="logout-request")

    assert session_issuer.resolve(raw_token=issued.raw_token) is None


def test_ops_channel_rejects_valid_ordinary_account_and_accepts_ops_admin(
    session, session_issuer: DatabaseSessionIssuer, owner: Account
) -> None:
    service = AuthenticationService(
        session=session,
        account_repository=AccountRepository(session),
        password_service=PasswordService(),
        session_issuer=session_issuer,
        login_rate_limiter=RedisLoginRateLimiter(redis_client=FakeRedis()),
        audit_service=AuditService(),
        required_capability="ops:access",
    )

    with pytest.raises(OpsAccessDenied):
        service.login(
            owner.email_normalized,
            "足够长的主管理账号口令 2026",
            "203.0.113.10",
            request_id="ordinary-ops-login",
        )

    owner.is_ops_admin = True
    issued = service.login(
        owner.email_normalized,
        "足够长的主管理账号口令 2026",
        "203.0.113.10",
        request_id="admin-ops-login",
    )

    assert session_issuer.resolve(raw_token=issued.raw_token) is not None
