from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from sqlalchemy.exc import OperationalError, TimeoutError as SQLAlchemyTimeoutError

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

_TRANSIENT_DATABASE_SQLSTATES: frozenset[str] = frozenset(
    {
        "08000",  # connection exception
        "08001",  # SQL client unable to establish SQL connection
        "08003",  # connection does not exist
        "08004",  # SQL server rejected connection
        "08006",  # connection failure
        "08007",  # transaction resolution unknown
        "40001",  # serialization failure
        "40P01",  # deadlock detected
        "55P03",  # lock not available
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
        return ImportFailure(code=error.code, retryable=error.code in _RETRYABLE_CODES)
    if isinstance(error, ImportErrorCode):
        return ImportFailure(code=error, retryable=error in _RETRYABLE_CODES)
    if isinstance(error, SQLAlchemyTimeoutError):
        return ImportFailure(
            code=ImportErrorCode.DATABASE_TEMPORARILY_UNAVAILABLE,
            retryable=True,
        )
    if isinstance(error, OperationalError):
        if _is_transient_database_error(error):
            return ImportFailure(
                code=ImportErrorCode.DATABASE_TEMPORARILY_UNAVAILABLE,
                retryable=True,
            )
        return ImportFailure(code=ImportErrorCode.IMPORT_CONTRACT_INVALID, retryable=False)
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


def _is_transient_database_error(error: OperationalError) -> bool:
    if error.connection_invalidated:
        return True
    sqlstate = getattr(error.orig, "sqlstate", None)
    if not isinstance(sqlstate, str):
        sqlstate = getattr(error.orig, "pgcode", None)
    return sqlstate in _TRANSIENT_DATABASE_SQLSTATES
