from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import AppEnv, Settings
from app.core.container import AppContainer
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.modules.accounts.router import get_authentication_service, get_session_issuer
from app.modules.accounts.service import AuthenticationFailed, IssuedSession, LoginRateLimited


@dataclass
class FakeAuthenticationService:
    issued: IssuedSession
    login_calls: list[tuple[str, str, str]]
    logout_calls: list[str]

    def login(self, email: str, password: str, source: str) -> IssuedSession:
        self.login_calls.append((email, password, source))
        return self.issued

    def logout(self, raw_token: str) -> None:
        self.logout_calls.append(raw_token)


@dataclass
class FakeSessionIssuer:
    principal: AuthenticatedPrincipal
    accepted_token: str

    def resolve(self, *, raw_token: str) -> AuthenticatedPrincipal | None:
        return self.principal if raw_token == self.accepted_token else None


class RateLimitedAuthenticationService:
    def login(self, _email: str, _password: str, _source: str) -> IssuedSession:
        raise LoginRateLimited()

    def logout(self, _raw_token: str) -> None:
        return None


class RejectedAuthenticationService:
    def login(self, _email: str, _password: str, _source: str) -> IssuedSession:
        raise AuthenticationFailed()

    def logout(self, _raw_token: str) -> None:
        return None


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
    application.dependency_overrides[get_authentication_service] = lambda: FakeAuthenticationService(
        issued=issued_session, login_calls=[], logout_calls=[]
    )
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


def test_production_login_cookie_uses_host_prefix_security_attributes(
    principal: AuthenticatedPrincipal, issued_session: IssuedSession
) -> None:
    settings = Settings(
        _env_file=None,
        app_env=AppEnv.PRODUCTION,
        app_origin="https://ozon.example.com",
        database_url="postgresql+psycopg://app:valid-password@postgres/ozon",
        redis_url="redis://redis:6379/0",
        session_cookie_secure=True,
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
