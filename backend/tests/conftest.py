import pytest

from app.core.config import AppEnv, Settings


pytest_plugins = (
    "tests.accounts.fixtures",
    "tests.imports.fixtures",
)


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env=AppEnv.TEST,
        app_origin="http://127.0.0.1:5173",
        session_cookie_secure=False,
    )
