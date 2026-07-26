from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID

import pytest

from app.core.pagination import (
    InvalidPageCursor,
    KeysetCursor,
    decode_keyset_cursor,
    encode_keyset_cursor,
)


CURSOR_ID = UUID("00000000-0000-0000-0000-000000000123")
SCOPE_DIGEST = "a" * 64


def test_keyset_cursor_round_trips_as_versioned_url_safe_base64_json() -> None:
    cursor = KeysetCursor(
        created_at=datetime(2026, 7, 27, 1, 2, 3, 456789, tzinfo=UTC),
        id=CURSOR_ID,
        scope_digest=SCOPE_DIGEST,
    )

    encoded = encode_keyset_cursor(cursor)

    assert "+" not in encoded
    assert "/" not in encoded
    assert "=" not in encoded
    decoded_payload = json.loads(
        base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    )
    assert decoded_payload == {
        "created_at": "2026-07-27T01:02:03.456789Z",
        "id": str(CURSOR_ID),
        "scope": SCOPE_DIGEST,
        "v": 1,
    }
    assert decode_keyset_cursor(encoded) == cursor


@pytest.mark.parametrize(
    "payload",
    [
        {
            "v": 2,
            "created_at": "2026-07-27T01:02:03.456789Z",
            "id": str(CURSOR_ID),
            "scope": SCOPE_DIGEST,
        },
        {
            "v": 1,
            "created_at": "2026-07-27T01:02:03",
            "id": str(CURSOR_ID),
            "scope": SCOPE_DIGEST,
        },
        {
            "v": 1,
            "created_at": "2026-07-27T09:02:03+08:00",
            "id": str(CURSOR_ID),
            "scope": SCOPE_DIGEST,
        },
        {
            "v": 1,
            "created_at": "2026-07-27T01:02:03.456789Z",
            "id": "not-a-uuid",
            "scope": SCOPE_DIGEST,
        },
        {
            "v": 1,
            "created_at": "2026-07-27T01:02:03.456789Z",
            "id": str(CURSOR_ID),
            "scope": "account@example.com",
        },
        {
            "v": 1,
            "created_at": "2026-07-27T01:02:03.456789Z",
            "id": str(CURSOR_ID),
            "scope": SCOPE_DIGEST,
            "unexpected": True,
        },
    ],
)
def test_keyset_cursor_rejects_noncanonical_payloads(payload: dict[str, object]) -> None:
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")

    with pytest.raises(InvalidPageCursor):
        decode_keyset_cursor(encoded)


@pytest.mark.parametrize("encoded", ["", "%%%", "bnVsbA", "W10"])
def test_keyset_cursor_rejects_malformed_tokens(encoded: str) -> None:
    with pytest.raises(InvalidPageCursor):
        decode_keyset_cursor(encoded)


def test_keyset_cursor_rejects_noncanonical_padding() -> None:
    encoded = encode_keyset_cursor(
        KeysetCursor(
            created_at=datetime(2026, 7, 27, 1, 2, 3, 456789, tzinfo=UTC),
            id=CURSOR_ID,
            scope_digest=SCOPE_DIGEST,
        )
    )

    with pytest.raises(InvalidPageCursor):
        decode_keyset_cursor(f"{encoded}=")


def test_keyset_cursor_encoder_requires_utc_and_digest_scope() -> None:
    with pytest.raises(InvalidPageCursor):
        encode_keyset_cursor(
            KeysetCursor(
                created_at=datetime(2026, 7, 27, 1, 2, 3),
                id=CURSOR_ID,
                scope_digest=SCOPE_DIGEST,
            )
        )
    with pytest.raises(InvalidPageCursor):
        encode_keyset_cursor(
            KeysetCursor(
                created_at=datetime(
                    2026,
                    7,
                    27,
                    9,
                    2,
                    3,
                    tzinfo=timezone(timedelta(hours=8)),
                ),
                id=CURSOR_ID,
                scope_digest=SCOPE_DIGEST,
            )
        )
