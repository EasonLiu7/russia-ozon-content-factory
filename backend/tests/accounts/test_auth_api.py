from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, cast
from uuid import uuid4

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from starlette.requests import Request
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import AppEnv, Settings
from app.core.container import AppContainer
from app.core.security import AuthenticatedPrincipal, PasswordService
from app.main import create_app
from app.modules.accounts.models import Account, AccountRole, Role
from app.modules.accounts.router import (
    _request_source,
    get_authentication_service,
    get_current_principal,
    get_session_issuer,
    require_capability,
)
from app.modules.audit.models import AuditEvent
from app.modules.accounts.service import (
    AuthenticationFailed,
    DatabaseSessionIssuer,
    IssuedSession,
    LoginRateLimited,
)


@dataclass
class FakeAuthenticationService:
    issued: IssuedSession
    login_calls: list[tuple[str, str, str, str]]
    logout_calls: list[tuple[str, str]]

    def login(self, email: str, password: str, source: str, *, request_id: str) -> IssuedSession:
        self.login_calls.append((email, password, source, request_id))
        return self.issued

    def logout(self, raw_token: str, *, request_id: str) -> None:
        self.logout_calls.append((raw_token, request_id))


@dataclass
class FakeSessionIssuer:
    principal: AuthenticatedPrincipal
    accepted_token: str

    def resolve(self, *, raw_token: str) -> AuthenticatedPrincipal | None:
        return self.principal if raw_token == self.accepted_token else None


class RateLimitedAuthenticationService:
    def login(
        self, _email: str, _password: str, _source: str, *, request_id: str
    ) -> IssuedSession:
        del request_id
        raise LoginRateLimited()

    def logout(self, _raw_token: str, *, request_id: str) -> None:
        del request_id
        return None


class RejectedAuthenticationService:
    def login(
        self, _email: str, _password: str, _source: str, *, request_id: str
    ) -> IssuedSession:
        del request_id
        raise AuthenticationFailed()

    def logout(self, _raw_token: str, *, request_id: str) -> None:
        del request_id
        return None


class InMemoryRedis:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}

    def eval(self, _script: str, _numkeys: int, key: str, _ttl: int) -> int:
        self.values[key] = self.values.get(key, 0) + 1
        return self.values[key]

    def get(self, key: str) -> int | None:
        return self.values.get(key)

    def delete(self, key: str) -> int:
        return int(self.values.pop(key, None) is not None)


@pytest.fixture()
def owner_credentials() -> dict[str, str]:
    return {"email": "owner@example.com", "password": "a-safe-test-password"}


@pytest.fixture()
def principal() -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        account_id=uuid4(),
        email_normalized="owner@example.com",
        roles=frozenset({"operator", "reviewer", "publisher"}),
        capabilities=frozenset({"import:create", "content:edit", "export:create"}),
    )


@pytest.fixture()
def issued_session() -> IssuedSession:
    now = datetime.now(UTC)
    return IssuedSession(raw_token="test-session-token", created_at=now, expires_at=now + timedelta(hours=12))


@pytest.fixture()
def client(test_settings, principal: AuthenticatedPrincipal, issued_session: IssuedSession) -> TestClient:
    application = create_app(settings=test_settings, container=cast(AppContainer, object()))
    fake_service = FakeAuthenticationService(
        issued=issued_session, login_calls=[], logout_calls=[]
    )
    application.state.fake_authentication_service = fake_service
    application.dependency_overrides[get_authentication_service] = lambda: fake_service
    application.dependency_overrides[get_session_issuer] = lambda: FakeSessionIssuer(
        principal=principal, accepted_token=issued_session.raw_token
    )
    return TestClient(application)


@pytest.fixture()
def authenticated_client(client: TestClient, test_settings, issued_session: IssuedSession) -> TestClient:
    client.cookies.set(test_settings.session_cookie_name, issued_session.raw_token)
    return client


def test_login_sets_http_only_session_cookie(client: TestClient, owner_credentials: dict[str, str]) -> None:
    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "http://127.0.0.1:5173"},
        json=owner_credentials,
    )

    assert response.status_code == 204
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Max-Age" not in cookie


def test_login_forwards_response_request_id_to_authentication_service(
    client: TestClient, owner_credentials: dict[str, str]
) -> None:
    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "http://127.0.0.1:5173", "X-Request-ID": "login-trace-1"},
        json=owner_credentials,
    )

    fake_service = cast(FakeAuthenticationService, client.app.state.fake_authentication_service)
    assert response.headers["X-Request-ID"] == "login-trace-1"
    assert fake_service.login_calls[-1][3] == "login-trace-1"


def test_login_and_logout_audits_share_response_request_ids(test_settings, session: Session) -> None:
    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    with factory.begin() as database_session:
        account = Account(
            email_normalized="trace-owner@example.com",
            password_hash=PasswordService().hash("足够长的主管理账号追踪口令 2026"),
        )
        account.roles = [AccountRole(role=role) for role in Role]
        database_session.add(account)

    container = AppContainer(
        settings=test_settings,
        session_factory=factory,
        redis_client=cast(object, InMemoryRedis()),
    )
    application = create_app(settings=test_settings, container=container)

    with TestClient(application) as real_client:
        login_response = real_client.post(
            "/api/v1/auth/login",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "X-Request-ID": "audit-login-trace",
            },
            json={
                "email": "trace-owner@example.com",
                "password": "足够长的主管理账号追踪口令 2026",
            },
        )
        logout_response = real_client.post(
            "/api/v1/auth/logout",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "X-Request-ID": "audit-logout-trace",
            },
        )

    with factory() as database_session:
        events = database_session.query(AuditEvent).order_by(AuditEvent.created_at).all()

    assert login_response.headers["X-Request-ID"] == events[0].request_id
    assert logout_response.headers["X-Request-ID"] == events[1].request_id


def test_capability_denial_is_audited_with_response_request_id(
    test_settings, session: Session
) -> None:
    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    denied_principal = AuthenticatedPrincipal(
        account_id=uuid4(),
        email_normalized="denied@example.com",
        roles=frozenset({"operator"}),
        capabilities=frozenset(),
    )
    container = AppContainer(
        settings=test_settings,
        session_factory=factory,
        redis_client=cast(object, InMemoryRedis()),
    )
    application = create_app(settings=test_settings, container=container)
    application.dependency_overrides[get_current_principal] = lambda: denied_principal

    @application.get("/api/v1/protected-test")
    def protected_test(
        _principal: Annotated[
            AuthenticatedPrincipal, Depends(require_capability("export:create"))
        ],
    ) -> dict[str, bool]:
        return {"ok": True}

    response = TestClient(application).get(
        "/api/v1/protected-test", headers={"X-Request-ID": "capability-denied-trace"}
    )

    with factory() as database_session:
        event = database_session.query(AuditEvent).one()

    assert response.status_code == 403
    assert response.headers["X-Request-ID"] == event.request_id == "capability-denied-trace"
    assert event.action == "authorization.capability_denied"
    assert event.actor_id == denied_principal.account_id
    assert event.context == {"capability": "export:create"}


def test_forwarded_source_is_used_only_for_explicitly_trusted_proxy(test_settings) -> None:
    settings = test_settings.model_copy(update={"trusted_proxy_cidrs": "172.30.0.10/32"})
    trusted_request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/login",
            "headers": [(b"x-forwarded-for", b"203.0.113.25")],
            "client": ("172.30.0.10", 12345),
        }
    )
    untrusted_request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/login",
            "headers": [(b"x-forwarded-for", b"198.51.100.99")],
            "client": ("198.51.100.10", 12345),
        }
    )

    assert _request_source(trusted_request, settings) == "203.0.113.25"
    assert _request_source(untrusted_request, settings) == "198.51.100.10"


def test_trusted_proxy_uses_rightmost_valid_forwarded_address(test_settings) -> None:
    settings = test_settings.model_copy(update={"trusted_proxy_cidrs": "172.30.0.10/32"})
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/login",
            "headers": [(b"x-forwarded-for", b"198.51.100.99, 203.0.113.25")],
            "client": ("172.30.0.10", 12345),
        }
    )

    assert _request_source(request, settings) == "203.0.113.25"


def test_trusted_proxy_without_valid_forwarded_header_falls_back_to_peer(test_settings) -> None:
    settings = test_settings.model_copy(update={"trusted_proxy_cidrs": "172.30.0.10/32"})
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/login",
            "headers": [(b"x-forwarded-for", b"not-an-ip")],
            "client": ("172.30.0.10", 12345),
        }
    )

    assert _request_source(request, settings) == "172.30.0.10"


def test_production_login_cookie_uses_host_prefix_security_attributes(
    principal: AuthenticatedPrincipal, issued_session: IssuedSession
) -> None:
    settings = Settings(
        _env_file=None,
        app_env=AppEnv.PRODUCTION,
        build_git_sha="1234567890abcdef1234567890abcdef12345678",
        build_version="0.3.0-p0-s02",
        build_channel="app",
        app_origin="https://ozon.example.com",
        database_url="postgresql+psycopg://app:valid-password@postgres/ozon",
        redis_url="redis://redis:6379/0",
        session_cookie_secure=True,
        s3_endpoint_url="https://s3.example.com",
        s3_public_endpoint_url="https://uploads.example.com",
        s3_bucket="ozon-content-factory",
        s3_region="us-east-1",
        s3_access_key_id="test-access-key",
        s3_secret_access_key="test-secret-key",
    )
    application = create_app(settings=settings, container=cast(AppContainer, object()))
    application.dependency_overrides[get_authentication_service] = lambda: FakeAuthenticationService(
        issued=issued_session, login_calls=[], logout_calls=[]
    )
    application.dependency_overrides[get_session_issuer] = lambda: FakeSessionIssuer(
        principal=principal, accepted_token=issued_session.raw_token
    )
    client = TestClient(application)

    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "https://ozon.example.com"},
        json={"email": "owner@example.com", "password": "a-safe-test-password"},
    )

    assert response.status_code == 204
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-ozon_session=")
    assert "Path=/" in cookie
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=lax" in cookie
    assert "Domain=" not in cookie
    assert "Max-Age" not in cookie


def test_me_returns_roles_and_capabilities_without_secrets(authenticated_client: TestClient) -> None:
    response = authenticated_client.get("/api/v1/auth/me")

    assert response.status_code == 200
    payload = response.json()
    assert set(payload["roles"]) == {"operator", "reviewer", "publisher"}
    assert payload["capabilities"] == sorted(payload["capabilities"])
    assert "password_hash" not in payload
    assert "token_digest" not in payload


def test_cross_origin_logout_is_rejected(authenticated_client: TestClient) -> None:
    response = authenticated_client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "https://attacker.example"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "ORIGIN_REJECTED"


def test_missing_origin_for_logout_is_rejected(authenticated_client: TestClient) -> None:
    response = authenticated_client.post("/api/v1/auth/logout")

    assert response.status_code == 403
    assert response.json()["code"] == "ORIGIN_REJECTED"


def test_logout_with_invalid_cookie_remains_idempotent_and_clears_cookie(
    client: TestClient, test_settings
) -> None:
    client.cookies.set(test_settings.session_cookie_name, "invalid-session")

    response = client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "http://127.0.0.1:5173"},
    )

    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]


def test_me_without_cookie_is_unauthorized(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["code"] == "SESSION_INVALID"


def test_login_rate_limit_includes_retry_after(test_settings) -> None:
    application = create_app(settings=test_settings, container=cast(AppContainer, object()))
    application.dependency_overrides[get_authentication_service] = RateLimitedAuthenticationService
    client = TestClient(application)

    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "http://127.0.0.1:5173"},
        json={"email": "owner@example.com", "password": "a-safe-test-password"},
    )

    assert response.status_code == 429
    assert response.json()["code"] == "LOGIN_RATE_LIMITED"
    assert response.headers["Retry-After"] == "900"


def test_login_failure_does_not_reveal_account_existence(test_settings) -> None:
    application = create_app(settings=test_settings, container=cast(AppContainer, object()))
    application.dependency_overrides[get_authentication_service] = RejectedAuthenticationService
    client = TestClient(application)

    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "http://127.0.0.1:5173"},
        json={"email": "owner@example.com", "password": "a-safe-test-password"},
    )

    assert response.status_code == 401
    assert response.json() == {"code": "AUTHENTICATION_FAILED", "message": "账号或密码错误"}


def test_ops_channel_rejects_valid_non_ops_account_with_explicit_reason(
    test_settings, session: Session
) -> None:
    settings = test_settings.model_copy(update={"build_channel": "ops"})
    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    with factory.begin() as database_session:
        account = Account(
            email_normalized="ordinary@example.com",
            password_hash=PasswordService().hash("TestOpsPassword12"),
        )
        account.roles = [AccountRole(role=role) for role in Role]
        database_session.add(account)
    application = create_app(
        settings=settings,
        container=AppContainer(
            settings=settings,
            session_factory=factory,
            redis_client=cast(object, InMemoryRedis()),
        ),
    )

    response = TestClient(application).post(
        "/api/v1/auth/login",
        headers={"Origin": "http://127.0.0.1:5173"},
        json={"email": "ordinary@example.com", "password": "TestOpsPassword12"},
    )

    assert response.status_code == 403
    assert response.json() == {
        "code": "OPS_ACCESS_REQUIRED",
        "message": "当前账号没有 OPS 管理权限",
    }


def test_ops_admin_can_change_password_and_all_existing_sessions_are_revoked(
    test_settings, session: Session
) -> None:
    settings = test_settings.model_copy(update={"build_channel": "ops"})
    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    with factory.begin() as database_session:
        account = Account(
            email_normalized="ops@example.com",
            password_hash=PasswordService().hash("TestOpsPassword12"),
            is_ops_admin=True,
        )
        database_session.add(account)
    application = create_app(
        settings=settings,
        container=AppContainer(
            settings=settings,
            session_factory=factory,
            redis_client=cast(object, InMemoryRedis()),
        ),
    )

    with TestClient(application) as ops_client:
        login_response = ops_client.post(
            "/api/v1/auth/login",
            headers={"Origin": "http://127.0.0.1:5173"},
            json={"email": "ops@example.com", "password": "TestOpsPassword12"},
        )
        change_response = ops_client.post(
            "/api/v1/auth/change-password",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "X-Request-ID": "ops-password-change",
            },
            json={
                "current_password": "TestOpsPassword12",
                "new_password": "RotatedOpsPass12",
            },
        )
        me_response = ops_client.get("/api/v1/auth/me")

    with factory() as database_session:
        changed_account = database_session.query(Account).one()
        audit = (
            database_session.query(AuditEvent)
            .filter(AuditEvent.action == "account.password_changed")
            .one()
        )

    assert login_response.status_code == 204
    assert change_response.status_code == 204
    assert "Max-Age=0" in change_response.headers["set-cookie"]
    assert me_response.status_code == 401
    assert PasswordService().verify("RotatedOpsPass12", changed_account.password_hash)
    assert audit.request_id == "ops-password-change"
    assert "password" not in str(audit.context).casefold()


def test_change_password_rejects_wrong_current_password_without_mutation(
    test_settings, session: Session
) -> None:
    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    with factory.begin() as database_session:
        account = Account(
            email_normalized="ops@example.com",
            password_hash=PasswordService().hash("TestOpsPassword12"),
            is_ops_admin=True,
        )
        database_session.add(account)
        database_session.flush()
        issuer = DatabaseSessionIssuer(session=database_session)
        issued = issuer.issue(principal=account.to_principal())
    application = create_app(
        settings=test_settings,
        container=AppContainer(
            settings=test_settings,
            session_factory=factory,
            redis_client=cast(object, InMemoryRedis()),
        ),
    )
    client = TestClient(application)
    client.cookies.set(test_settings.session_cookie_name, issued.raw_token)

    response = client.post(
        "/api/v1/auth/change-password",
        headers={"Origin": "http://127.0.0.1:5173"},
        json={
            "current_password": "WrongPassword",
            "new_password": "RotatedOpsPass12",
        },
    )

    with factory() as database_session:
        unchanged = database_session.query(Account).one()
    assert response.status_code == 400
    assert response.json()["code"] == "CURRENT_PASSWORD_INVALID"
    assert PasswordService().verify("TestOpsPassword12", unchanged.password_hash)


def test_login_rejects_unexpected_fields(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "http://127.0.0.1:5173"},
        json={
            "email": "owner@example.com",
            "password": "a-safe-test-password",
            "token": "must-not-be-accepted",
        },
    )

    assert response.status_code == 422
