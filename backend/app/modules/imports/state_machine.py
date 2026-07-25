from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from sqlalchemy.exc import OperationalError

from app.modules.imports.enums import ImportErrorCode, ImportJobStatus


ALLOWED_TRANSITIONS: frozenset[tuple[ImportJobStatus, ImportJobStatus]] = frozenset(
    {
        (ImportJobStatus.UPLOADING, ImportJobStatus.READY_TO_CONFIRM),
        (ImportJobStatus.READY_TO_CONFIRM, ImportJobStatus.QUEUED),
        (ImportJobStatus.QUEUED, ImportJobStatus.VALIDATING),
        (ImportJobStatus.VALIDATING, ImportJobStatus.SPLITTING_SKUS),
        (ImportJobStatus.SPLITTING_SKUS, ImportJobStatus.SUCCEEDED),
        (ImportJobStatus.QUEUED, ImportJobStatus.FAILED_RETRYABLE),
        (ImportJobStatus.VALIDATING, ImportJobStatus.FAILED_RETRYABLE),
        (ImportJobStatus.SPLITTING_SKUS, ImportJobStatus.FAILED_RETRYABLE),
        (ImportJobStatus.FAILED_RETRYABLE, ImportJobStatus.QUEUED),
        (ImportJobStatus.QUEUED, ImportJobStatus.FAILED_BLOCKED),
        (ImportJobStatus.VALIDATING, ImportJobStatus.FAILED_BLOCKED),
        (ImportJobStatus.SPLITTING_SKUS, ImportJobStatus.FAILED_BLOCKED),
        (ImportJobStatus.FAILED_RETRYABLE, ImportJobStatus.FAILED_BLOCKED),
    }
)

_RETRYABLE_CODES: frozenset[ImportErrorCode] = frozenset(
    {
        ImportErrorCode.BROKER_TEMPORARILY_UNAVAILABLE,
        ImportErrorCode.DATABASE_TEMPORARILY_UNAVAILABLE,
    }
)


@dataclass(frozen=True)
class ImportFailure:
    code: ImportErrorCode
    retryable: bool


def ensure_transition_allowed(current: ImportJobStatus, target: ImportJobStatus) -> None:
    if (current, target) not in ALLOWED_TRANSITIONS:
        raise ValueError(f"Import transition {current.value} -> {target.value} is not allowed")


def classify_import_error(error: object) -> ImportFailure:
    if isinstance(error, ImportFailure):
        return error
    if isinstance(error, ImportErrorCode):
        return ImportFailure(code=error, retryable=error in _RETRYABLE_CODES)
    if isinstance(error, OperationalError):
        return ImportFailure(
            code=ImportErrorCode.DATABASE_TEMPORARILY_UNAVAILABLE,
            retryable=True,
        )
    if isinstance(error, (RedisConnectionError, RedisTimeoutError)):
        return ImportFailure(
            code=ImportErrorCode.BROKER_TEMPORARILY_UNAVAILABLE,
            retryable=True,
        )
    return ImportFailure(code=ImportErrorCode.IMPORT_CONTRACT_INVALID, retryable=False)


def retry_delay(attempt_count: int) -> timedelta | None:
    retry_delays = {
        1: timedelta(seconds=5),
        2: timedelta(seconds=30),
    }
    return retry_delays.get(attempt_count)
