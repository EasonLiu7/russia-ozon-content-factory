from pydantic import ValidationError
import pytest

from app.core.config import AppEnv, Settings


def production_values() -> dict[str, object]:
    return {
        "app_env": AppEnv.PRODUCTION,
        "database_url": "postgresql+psycopg://app:invalid@postgres/app",
        "redis_url": "redis://redis:6379/0",
        "app_origin": "https://ozon.example.com",
        "session_ttl_seconds": 43_200,
        "session_cookie_secure": True,
    }


def test_production_requires_secure_cookie() -> None:
    values = production_values() | {"session_cookie_secure": False}
    with pytest.raises(ValidationError, match="Secure"):
        Settings(_env_file=None, **values)


def test_production_requires_https_origin() -> None:
    values = production_values() | {"app_origin": "http://ozon.example.com"}
    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(_env_file=None, **values)


@pytest.mark.parametrize("ttl_seconds", [3_600, 43_201])
def test_session_ttl_must_be_exactly_twelve_hours(ttl_seconds: int) -> None:
    values = production_values() | {"session_ttl_seconds": ttl_seconds}
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_session_ttl_accepts_the_environment_string_for_twelve_hours() -> None:
    settings = Settings(_env_file=None, session_ttl_seconds="43200")

    assert settings.session_ttl_seconds == 43_200


def test_production_rejects_example_database_value() -> None:
    values = production_values() | {
        "database_url": "postgresql+psycopg://app:example-only-not-a-real-password@postgres/app"
    }
    with pytest.raises(ValidationError, match="placeholder"):
        Settings(_env_file=None, **values)


def test_production_requires_psycopg_postgresql_database_url() -> None:
    values = production_values() | {"database_url": "sqlite:///prod.db"}
    with pytest.raises(ValidationError, match="PostgreSQL"):
        Settings(_env_file=None, **values)


def test_production_rejects_unparseable_database_url() -> None:
    values = production_values() | {"database_url": "not a database URL"}
    with pytest.raises(ValidationError, match="valid PostgreSQL"):
        Settings(_env_file=None, **values)


def test_invalid_trusted_proxy_cidr_is_rejected() -> None:
    with pytest.raises(ValidationError, match="trusted proxy CIDR"):
        Settings(_env_file=None, trusted_proxy_cidrs="not-a-cidr")
