import json
import logging
import sys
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


def test_reviewer_probe_string_arguments_do_not_leak() -> None:
    record = logging.LogRecord(
        name="app.security",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg="request token=%s password=%s",
        args=("reviewer-raw-token", "reviewer-raw-password"),
        exc_info=None,
    )

    assert SensitiveDataFilter().filter(record)
    payload = json.loads(StructuredFormatter().format(record))
    assert payload == {
        "event": "[REDACTED]",
        "level": "WARNING",
        "logger": "app.security",
    }


def test_string_and_bytes_log_arguments_are_always_redacted() -> None:
    record = logging.LogRecord(
        name="app.security",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="request values: %s %s %s",
        args=("raw-string", b"raw-bytes", 7),
        exc_info=None,
    )

    assert SensitiveDataFilter().filter(record)
    payload = json.loads(StructuredFormatter().format(record))
    assert payload["event"] == "request values: [REDACTED] [REDACTED] 7"
    assert "raw-string" not in payload["event"]
    assert "raw-bytes" not in payload["event"]


def test_direct_sensitive_message_is_redacted() -> None:
    record = logging.LogRecord(
        name="app.security",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="session_token=direct-raw-token",
        args=(),
        exc_info=None,
    )

    assert SensitiveDataFilter().filter(record)
    payload = json.loads(StructuredFormatter().format(record))
    assert payload["event"] == "[REDACTED]"
    assert "direct-raw-token" not in payload["event"]


def test_exception_text_is_replaced_by_safe_type_metadata() -> None:
    try:
        raise RuntimeError("password=exception-password session=exception-session")
    except RuntimeError:
        exc_info = sys.exc_info()

    record = logging.LogRecord(
        name="app.security",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="request failed",
        args=(),
        exc_info=exc_info,
    )

    assert SensitiveDataFilter().filter(record)
    formatted = StructuredFormatter().format(record)
    payload = json.loads(formatted)
    assert payload["event"] == "request failed"
    assert payload["level"] == "ERROR"
    assert payload["logger"] == "app.security"
    assert payload["exception_type"] == "RuntimeError"
    assert "exception-password" not in formatted
    assert "exception-session" not in formatted
