from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID


_CURSOR_VERSION = 1
_CURSOR_KEYS = frozenset({"v", "created_at", "id", "scope"})
_MAX_CURSOR_LENGTH = 2048
_URLSAFE_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
_UTC_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$"
)
_SCOPE_DIGEST_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class InvalidPageCursor(ValueError):
    """The page cursor is malformed, unsupported, or outside its query scope."""


@dataclass(frozen=True, slots=True)
class KeysetCursor:
    created_at: datetime
    id: UUID
    scope_digest: str


def encode_keyset_cursor(cursor: KeysetCursor) -> str:
    created_at = _require_utc(cursor.created_at)
    _require_scope_digest(cursor.scope_digest)
    payload = {
        "created_at": created_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "id": str(cursor.id),
        "scope": cursor.scope_digest,
        "v": _CURSOR_VERSION,
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(encoded).decode("ascii").rstrip("=")


def decode_keyset_cursor(value: str) -> KeysetCursor:
    if (
        not value
        or len(value) > _MAX_CURSOR_LENGTH
        or _URLSAFE_TOKEN_PATTERN.fullmatch(value) is None
    ):
        raise InvalidPageCursor()
    try:
        raw = base64.b64decode(
            value + "=" * (-len(value) % 4),
            altchars=b"-_",
            validate=True,
        )
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        if not isinstance(payload, dict) or frozenset(payload) != _CURSOR_KEYS:
            raise InvalidPageCursor()
        if type(payload["v"]) is not int or payload["v"] != _CURSOR_VERSION:
            raise InvalidPageCursor()

        raw_created_at = payload["created_at"]
        raw_id = payload["id"]
        raw_scope = payload["scope"]
        if (
            not isinstance(raw_created_at, str)
            or _UTC_TIMESTAMP_PATTERN.fullmatch(raw_created_at) is None
            or not isinstance(raw_id, str)
            or not isinstance(raw_scope, str)
        ):
            raise InvalidPageCursor()
        created_at = datetime.strptime(
            raw_created_at, "%Y-%m-%dT%H:%M:%S.%fZ"
        ).replace(tzinfo=UTC)
        cursor_id = UUID(raw_id)
        if str(cursor_id) != raw_id:
            raise InvalidPageCursor()
        _require_scope_digest(raw_scope)
        cursor = KeysetCursor(
            created_at=created_at,
            id=cursor_id,
            scope_digest=raw_scope,
        )
        if encode_keyset_cursor(cursor) != value:
            raise InvalidPageCursor()
        return cursor
    except (
        binascii.Error,
        UnicodeDecodeError,
        json.JSONDecodeError,
        KeyError,
        TypeError,
        ValueError,
    ) as error:
        if isinstance(error, InvalidPageCursor):
            raise
        raise InvalidPageCursor() from error


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise InvalidPageCursor()
    return value.astimezone(UTC)


def _require_scope_digest(value: str) -> None:
    if _SCOPE_DIGEST_PATTERN.fullmatch(value) is None:
        raise InvalidPageCursor()


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise InvalidPageCursor()
        value[key] = item
    return value
