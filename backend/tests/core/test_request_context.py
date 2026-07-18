import logging
from typing import cast

from fastapi.testclient import TestClient

from app.core.container import AppContainer
from app.core.logging import SensitiveDataFilter, StructuredFormatter
from app.main import create_app


def test_invalid_request_id_is_replaced(test_settings) -> None:
    client = TestClient(create_app(settings=test_settings, container=cast(AppContainer, object())))

    response = client.get("/api/v1/health", headers={"X-Request-ID": "x" * 500})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] != "x" * 500
    assert len(response.headers["X-Request-ID"]) <= 64


def test_sensitive_log_values_are_redacted_recursively() -> None:
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="request completed",
        args=(),
        exc_info=None,
    )
    record.context = {"nested": [{"Authorization": "secret"}], "safe": "kept"}

    assert SensitiveDataFilter().filter(record)
    assert record.context == {"nested": [{"Authorization": "[REDACTED]"}], "safe": "kept"}


def test_sensitive_log_format_arguments_are_redacted() -> None:
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="request context: %s",
        args=({"password": "secret-password", "session_token": "raw-session"},),
        exc_info=None,
    )

    assert SensitiveDataFilter().filter(record)
    formatted = StructuredFormatter().format(record)
    assert "secret-password" not in formatted
    assert "raw-session" not in formatted
    assert "[REDACTED]" in formatted
