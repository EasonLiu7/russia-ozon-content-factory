from enum import StrEnum
from functools import lru_cache
from ipaddress import IPv4Network, IPv6Network, ip_network
from pydantic import AnyHttpUrl, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class AppEnv(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: AppEnv = AppEnv.DEVELOPMENT
    database_url: str = "postgresql+psycopg://ozon:change-me@127.0.0.1:5432/ozon"
    redis_url: str = "redis://127.0.0.1:6379/0"
    app_origin: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:5173")
    session_ttl_seconds: int = 43_200
    session_cookie_secure: bool = False
    trusted_proxy_cidrs: str = ""

    @field_validator("session_ttl_seconds")
    @classmethod
    def validate_session_ttl_seconds(cls, value: int) -> int:
        if value != 43_200:
            raise ValueError("session TTL must be exactly twelve hours")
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
        if self.app_env is AppEnv.PRODUCTION:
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
        return self

    @property
    def session_cookie_name(self) -> str:
        return "__Host-ozon_session" if self.app_env is AppEnv.PRODUCTION else "ozon_session"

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
