from pydantic import ValidationError
import pytest

from app.core.config import (
    AppEnv,
    SchemaVersionUnsupported,
    Settings,
    select_import_manifest_schema_version,
)


def production_values() -> dict[str, object]:
    return {
        "app_env": AppEnv.PRODUCTION,
        "build_git_sha": "1234567890abcdef1234567890abcdef12345678",
        "build_version": "0.3.0-p0-s02",
        "build_channel": "app",
        "database_url": "postgresql+psycopg://app:invalid@postgres/app",
        "redis_url": "redis://redis:6379/0",
        "app_origin": "https://ozon.example.com",
        "session_ttl_seconds": 43_200,
        "session_cookie_secure": True,
        "s3_endpoint_url": "https://s3.example.com",
        "s3_public_endpoint_url": "https://uploads.example.com",
        "s3_bucket": "ozon-content-factory",
        "s3_region": "us-east-1",
        "s3_access_key_id": "production-access-key",
        "s3_secret_access_key": "production-secret-key",
    }


@pytest.mark.parametrize("build_git_sha", ["development", "latest", "12345678901"])
def test_production_requires_fixed_build_sha(build_git_sha: str) -> None:
    with pytest.raises(ValidationError, match="fixed Git SHA"):
        Settings(
            _env_file=None,
            **(production_values() | {"build_git_sha": build_git_sha}),
        )


def staging_values() -> dict[str, object]:
    return {
        "app_env": AppEnv.STAGING,
        "database_url": "postgresql+psycopg://app:synthetic@postgres/app",
        "redis_url": "redis://redis:6379/0",
        "app_origin": "http://127.0.0.1:18080",
        "session_ttl_seconds": 43_200,
        "session_cookie_secure": False,
        "s3_endpoint_url": "http://minio:9000",
        "s3_public_endpoint_url": "http://127.0.0.1:19000",
        "s3_bucket": "guangxu-erp-p0-s01-staging",
        "s3_region": "us-east-1",
        "s3_access_key_id": "staging-access-key",
        "s3_secret_access_key": "staging-secret-key",
    }


def test_staging_allows_only_the_approved_loopback_http_endpoints() -> None:
    settings = Settings(_env_file=None, **staging_values())

    assert settings.app_env is AppEnv.STAGING
    assert settings.session_cookie_secure is False
    assert settings.session_cookie_samesite == "strict"
    assert str(settings.app_origin) == "http://127.0.0.1:18080/"
    assert str(settings.s3_public_endpoint_url) == "http://127.0.0.1:19000/"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("app_origin", "http://localhost:18080"),
        ("app_origin", "http://127.0.0.1:8080"),
        ("app_origin", "http://staging.example.com"),
        ("s3_public_endpoint_url", "http://localhost:19000"),
        ("s3_public_endpoint_url", "http://127.0.0.1:9000"),
        ("s3_public_endpoint_url", "https://uploads.example.com"),
        ("session_cookie_secure", True),
    ],
)
def test_staging_rejects_any_endpoint_or_cookie_outside_the_exact_exception(
    field: str,
    value: object,
) -> None:
    with pytest.raises(ValidationError, match="staging"):
        Settings(_env_file=None, **(staging_values() | {field: value}))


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


def test_s3_presign_seconds_defaults_to_fifteen_minutes() -> None:
    assert Settings(_env_file=None).s3_presign_seconds == 900


def test_s3_bucket_must_not_be_blank() -> None:
    with pytest.raises(ValidationError, match="S3 bucket"):
        Settings(_env_file=None, s3_bucket="   ")


@pytest.mark.parametrize("s3_presign_seconds", [0, 901])
def test_s3_presign_seconds_must_be_between_one_and_fifteen_minutes(
    s3_presign_seconds: int,
) -> None:
    with pytest.raises(ValidationError, match="S3 presign"):
        Settings(_env_file=None, s3_presign_seconds=s3_presign_seconds)


def test_production_rejects_example_s3_credentials() -> None:
    values = production_values() | {"s3_secret_access_key": "example-only-not-a-real-password"}

    with pytest.raises(ValidationError, match="S3 credentials"):
        Settings(_env_file=None, **values)


def test_production_rejects_http_public_s3_endpoint() -> None:
    values = production_values() | {"s3_public_endpoint_url": "http://uploads.example.com"}

    with pytest.raises(ValidationError, match="public S3 endpoint"):
        Settings(_env_file=None, **values)


def test_production_rejects_http_external_internal_s3_endpoint() -> None:
    values = production_values() | {"s3_endpoint_url": "http://s3.example.com"}

    with pytest.raises(ValidationError, match="S3 endpoint"):
        Settings(_env_file=None, **values)


@pytest.mark.parametrize(
    "s3_public_endpoint_url",
    [
        "https://minio:9000",
        "https://localhost:9000",
        "https://127.0.0.1:9000",
        "https://10.0.0.10:9000",
        "https://169.254.1.1:9000",
    ],
)
def test_production_rejects_internal_public_s3_host(
    s3_public_endpoint_url: str,
) -> None:
    values = production_values() | {"s3_public_endpoint_url": s3_public_endpoint_url}

    with pytest.raises(ValidationError, match="public S3 endpoint"):
        Settings(_env_file=None, **values)


def test_development_allows_loopback_public_s3_endpoint_over_http() -> None:
    settings = Settings(
        _env_file=None,
        app_env=AppEnv.DEVELOPMENT,
        s3_public_endpoint_url="http://127.0.0.1:9000",
    )

    assert str(settings.s3_public_endpoint_url) == "http://127.0.0.1:9000/"


def test_import_manifest_schema_version_selector_only_accepts_v11() -> None:
    assert select_import_manifest_schema_version("1.1") == "1.1"

    with pytest.raises(SchemaVersionUnsupported) as error:
        select_import_manifest_schema_version("1.0")

    assert error.value.code == "SCHEMA_VERSION_UNSUPPORTED"


def test_ozon_read_requires_https_credentials_and_stable_store_reference() -> None:
    with pytest.raises(ValidationError, match="Ozon read-only integration"):
        Settings(
            _env_file=None,
            ozon_read_enabled=True,
            ozon_api_base_url="http://api-seller.ozon.ru",
            ozon_client_id="client",
            ozon_api_key="key",
            ozon_store_reference="ozon-test",
        )

    settings = Settings(
        _env_file=None,
        ozon_read_enabled=True,
        ozon_api_base_url="https://api-seller.ozon.ru",
        ozon_client_id="client",
        ozon_api_key="key",
        ozon_store_reference="ozon-test",
    )

    assert settings.ozon_read_enabled is True
    assert settings.ozon_client_id.get_secret_value() == "client"
    assert settings.ozon_api_key.get_secret_value() == "key"
