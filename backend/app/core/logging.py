import json
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from app.modules.audit.service import SENSITIVE_KEYS, _normalized_key

REDACTED = "[REDACTED]"
_STANDARD_LOG_RECORD_KEYS = frozenset(logging.makeLogRecord({}).__dict__)


def _contains_sensitive_marker(value: str) -> bool:
    normalized = _normalized_key(value)
    return any(marker in normalized for marker in SENSITIVE_KEYS)


def _sanitize_log_value(value: object) -> object:
    if isinstance(value, str):
        return REDACTED if _contains_sensitive_marker(value) else value
    if isinstance(value, (bytes, bytearray)):
        decoded = bytes(value).decode("utf-8", errors="ignore")
        return REDACTED if _contains_sensitive_marker(decoded) else value
    if isinstance(value, Mapping):
        return {
            key: REDACTED
            if isinstance(key, str) and any(marker in _normalized_key(key) for marker in SENSITIVE_KEYS)
            else _sanitize_log_value(item)
            for key, item in value.items()
        }
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [_sanitize_log_value(item) for item in value]
    return value


def _sanitize_log_argument(value: object) -> object:
    if isinstance(value, (str, bytes, bytearray)):
        return REDACTED
    if isinstance(value, Mapping):
        return {
            key: REDACTED
            if isinstance(key, str) and _contains_sensitive_marker(key)
            else _sanitize_log_argument(item)
            for key, item in value.items()
        }
    if isinstance(value, Sequence):
        return [_sanitize_log_argument(item) for item in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return REDACTED


class SensitiveDataFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        for key, value in tuple(record.__dict__.items()):
            if key in _STANDARD_LOG_RECORD_KEYS:
                continue
            if any(marker in _normalized_key(key) for marker in SENSITIVE_KEYS):
                setattr(record, key, REDACTED)
            else:
                setattr(record, key, _sanitize_log_value(value))

        exception_type: str | None = None
        if record.exc_info is not None and record.exc_info[0] is not None:
            exception_type = record.exc_info[0].__name__
        elif record.exc_text:
            exception_type = "Exception"
        record.exc_info = None
        record.exc_text = None
        if exception_type is None:
            record.__dict__.pop("exception_type", None)
        else:
            record.exception_type = exception_type

        if isinstance(record.msg, str) and _contains_sensitive_marker(record.msg):
            record.msg = REDACTED
            record.args = ()
        elif isinstance(record.msg, (bytes, bytearray)):
            record.msg = REDACTED
            record.args = ()
        else:
            record.msg = _sanitize_log_value(record.msg)
            if isinstance(record.args, Mapping):
                record.args = {
                    key: REDACTED
                    if isinstance(key, str) and _contains_sensitive_marker(key)
                    else _sanitize_log_argument(value)
                    for key, value in record.args.items()
                }
            elif record.args is not None:
                record.args = tuple(_sanitize_log_argument(value) for value in record.args)
        return True


class StructuredFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "event": record.getMessage(),
            "level": record.levelname,
            "logger": record.name,
        }
        for key in ("request_id", "method", "path", "status_code", "exception_type"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging() -> None:
    logger = logging.getLogger("app")
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.addFilter(SensitiveDataFilter())
    handler.setFormatter(StructuredFormatter())
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
