from enum import StrEnum
from functools import lru_cache

from pydantic import AnyHttpUrl, Field, model_validator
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
    session_ttl_seconds: int = Field(default=43_200, ge=1, le=43_200)
    session_cookie_secure: bool = False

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


@lru_cache
def get_settings() -> Settings:
    return Settings()
