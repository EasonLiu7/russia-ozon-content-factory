import json
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from app.modules.audit.service import SENSITIVE_KEYS, _normalized_key

REDACTED = "[REDACTED]"
_STANDARD_LOG_RECORD_KEYS = frozenset(logging.makeLogRecord({}).__dict__)


def _sanitize_log_value(value: object) -> object:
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


class SensitiveDataFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        for key, value in tuple(record.__dict__.items()):
            if key in _STANDARD_LOG_RECORD_KEYS:
                continue
            if any(marker in _normalized_key(key) for marker in SENSITIVE_KEYS):
                setattr(record, key, REDACTED)
            else:
                setattr(record, key, _sanitize_log_value(value))
        record.msg = _sanitize_log_value(record.msg)
        if isinstance(record.args, Mapping):
            record.args = {
                key: REDACTED
                if isinstance(key, str)
                and any(marker in _normalized_key(key) for marker in SENSITIVE_KEYS)
                else _sanitize_log_value(value)
                for key, value in record.args.items()
            }
        elif record.args is not None:
            record.args = tuple(_sanitize_log_value(value) for value in record.args)
        return True


class StructuredFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "event": record.getMessage(),
            "level": record.levelname,
            "logger": record.name,
        }
        for key in ("request_id", "method", "path", "status_code"):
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
