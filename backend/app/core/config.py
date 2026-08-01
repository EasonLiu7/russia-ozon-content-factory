from enum import StrEnum
from functools import lru_cache
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from decimal import Decimal
from typing import Literal
from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class AppEnv(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class SchemaVersionUnsupported(ValueError):
    code = "SCHEMA_VERSION_UNSUPPORTED"

    def __init__(self, schema_version: str) -> None:
        super().__init__(self.code)
        self.schema_version = schema_version


def select_import_manifest_schema_version(schema_version: str) -> str:
    if schema_version != "1.1":
        raise SchemaVersionUnsupported(schema_version)
    return schema_version


def _is_internal_s3_host(host: str) -> bool:
    normalized_host = host.rstrip(".").lower()
    if normalized_host in {"localhost", "minio"} or normalized_host.endswith(".local"):
        return True
    try:
        address = ip_address(normalized_host)
    except ValueError:
        return False
    return address.is_private or address.is_loopback or address.is_link_local


def _is_example_credential(value: str) -> bool:
    normalized_value = value.lower()
    return any(marker in normalized_value for marker in ("example", "change-me", "not-a-real"))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: AppEnv = AppEnv.DEVELOPMENT
    build_git_sha: str = "development"
    build_version: str = "0.0.0-development"
    build_channel: str = "development"
    database_url: str = "postgresql+psycopg://ozon:change-me@127.0.0.1:5432/ozon"
    redis_url: str = "redis://127.0.0.1:6379/0"
    app_origin: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:5173")
    session_ttl_seconds: int = 43_200
    session_cookie_secure: bool = False
    trusted_proxy_cidrs: str = ""
    s3_endpoint_url: AnyHttpUrl = AnyHttpUrl("http://minio:9000")
    s3_public_endpoint_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:9000")
    s3_bucket: str = "ozon-content-factory"
    s3_region: str = "us-east-1"
    s3_access_key_id: str = "example-minio-user"
    s3_secret_access_key: str = "example-only-not-a-real-password"
    s3_presign_seconds: int = 900
    import_task_soft_time_limit_seconds: int = Field(default=240, gt=0)
    import_task_time_limit_seconds: int = Field(default=300, gt=0)
    import_processing_lease_seconds: int = Field(default=360, gt=0)
    import_outbox_lease_seconds: int = Field(default=60, gt=0)
    import_outbox_batch_size: int = Field(default=50, gt=0, le=1000)
    ai_image_enabled: bool = False
    ai_image_base_url: str = ""
    ai_image_api_key: SecretStr = SecretStr("")
    ai_image_model: str = "gpt-image-2"
    ai_image_provider_profile: str = "gpt-image-2-official-key"
    ai_image_request_price_cny: Decimal = Field(default=Decimal("0.30"), gt=0)
    ai_image_price_version: str = "marketplace-reference-2026-07"
    ai_image_timeout_seconds: int = Field(default=180, ge=30, le=300)
    ai_content_enabled: bool = False
    ai_content_base_url: str = ""
    ai_content_api_key: SecretStr = SecretStr("")
    ai_content_model: str = "gpt-4.1-mini"
    ai_content_timeout_seconds: int = Field(default=90, ge=10, le=180)
    ozon_read_enabled: bool = False
    ozon_api_base_url: str = "https://api-seller.ozon.ru"
    ozon_client_id: SecretStr = SecretStr("")
    ozon_api_key: SecretStr = SecretStr("")
    ozon_store_reference: str = ""
    ozon_timeout_seconds: int = Field(default=30, ge=5, le=120)

    @field_validator("session_ttl_seconds")
    @classmethod
    def validate_session_ttl_seconds(cls, value: int) -> int:
        if value != 43_200:
            raise ValueError("session TTL must be exactly twelve hours")
        return value

    @field_validator("build_git_sha", "build_version", "build_channel")
    @classmethod
    def validate_build_identity(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or len(normalized) > 128:
            raise ValueError("build identity values must contain 1 to 128 characters")
        return normalized

    @field_validator("s3_bucket")
    @classmethod
    def validate_s3_bucket(cls, value: str) -> str:
        bucket = value.strip()
        if not bucket:
            raise ValueError("S3 bucket must not be blank")
        return bucket

    @field_validator("s3_presign_seconds")
    @classmethod
    def validate_s3_presign_seconds(cls, value: int) -> int:
        if not 1 <= value <= 900:
            raise ValueError("S3 presign seconds must be between 1 and 900")
        return value

    @field_validator("trusted_proxy_cidrs")
    @classmethod
    def validate_trusted_proxy_cidrs(cls, value: str) -> str:
        if not value.strip():
            return ""
        try:
            networks = [ip_network(item.strip(), strict=False) for item in value.split(",")]
        except ValueError as error:
            raise ValueError("trusted proxy CIDR must contain valid IP networks") from error
        return ",".join(str(network) for network in networks)

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.import_task_time_limit_seconds <= self.import_task_soft_time_limit_seconds:
            raise ValueError("import task hard time limit must exceed soft time limit")
        if self.import_processing_lease_seconds <= self.import_task_time_limit_seconds:
            raise ValueError("import processing lease must exceed hard time limit")
        if self.ai_image_enabled and (
            not self.ai_image_base_url.startswith("https://")
            or not self.ai_image_api_key.get_secret_value()
            or not self.ai_image_model.strip()
            or not self.ai_image_price_version.strip()
        ):
            raise ValueError(
                "AI image provider requires HTTPS base URL, API key and model when enabled"
            )
        if self.ai_content_enabled and (
            not self.ai_content_base_url.startswith("https://")
            or not self.ai_content_api_key.get_secret_value()
            or not self.ai_content_model.strip()
        ):
            raise ValueError(
                "AI content provider requires HTTPS base URL, API key and model when enabled"
            )
        if self.ozon_read_enabled and (
            not self.ozon_api_base_url.startswith("https://")
            or not self.ozon_client_id.get_secret_value()
            or not self.ozon_api_key.get_secret_value()
            or not self.ozon_store_reference.strip()
        ):
            raise ValueError(
                "Ozon read-only integration requires HTTPS, credentials and store reference"
            )
        if self.app_env is AppEnv.STAGING:
            if self.session_cookie_secure:
                raise ValueError("staging session cookie must remain non-Secure behind SSH")
            if str(self.app_origin).rstrip("/") != "http://127.0.0.1:18080":
                raise ValueError("staging app origin must be exact loopback endpoint")
            if (
                str(self.s3_public_endpoint_url).rstrip("/")
                != "http://127.0.0.1:19000"
            ):
                raise ValueError("staging public S3 endpoint must be exact loopback endpoint")
        if self.app_env is AppEnv.PRODUCTION:
            if (
                len(self.build_git_sha) < 12
                or self.build_git_sha == "development"
                or self.build_git_sha == "latest"
            ):
                raise ValueError("production build must use a fixed Git SHA")
            if not self.session_cookie_secure:
                raise ValueError("production session cookie must use Secure")
            if self.app_origin.scheme != "https":
                raise ValueError("production app origin must use HTTPS")
            try:
                database_url = make_url(self.database_url)
            except ArgumentError as error:
                raise ValueError("production database URL must be a valid PostgreSQL URL") from error
            if database_url.drivername != "postgresql+psycopg":
                raise ValueError("production database URL must use PostgreSQL psycopg")
            if any(marker in self.database_url for marker in ("change-me", "example-only", "not-a-real")):
                raise ValueError("production database URL cannot use placeholder values")
            if _is_example_credential(self.s3_access_key_id) or _is_example_credential(
                self.s3_secret_access_key
            ):
                raise ValueError("production S3 credentials cannot use placeholder values")
            s3_host = self.s3_endpoint_url.host
            if self.s3_endpoint_url.scheme == "http" and (
                s3_host is None or not _is_internal_s3_host(s3_host)
            ):
                raise ValueError("production S3 endpoint must use HTTPS when external")
            public_s3_host = self.s3_public_endpoint_url.host
            if (
                self.s3_public_endpoint_url.scheme != "https"
                or public_s3_host is None
                or _is_internal_s3_host(public_s3_host)
            ):
                raise ValueError(
                    "production public S3 endpoint must use HTTPS and an external host"
                )
        return self

    @property
    def session_cookie_name(self) -> str:
        return "__Host-ozon_session" if self.app_env is AppEnv.PRODUCTION else "ozon_session"

    @property
    def session_cookie_samesite(self) -> Literal["lax", "strict"]:
        return "strict" if self.app_env is AppEnv.STAGING else "lax"

    @property
    def trusted_proxy_networks(self) -> tuple[IPv4Network | IPv6Network, ...]:
        if not self.trusted_proxy_cidrs:
            return ()
        return tuple(
            ip_network(item, strict=False) for item in self.trusted_proxy_cidrs.split(",")
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
