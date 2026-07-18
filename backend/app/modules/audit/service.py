from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.audit.models import AuditEvent

SENSITIVE_KEYS = {
    "cookie",
    "token",
    "authorization",
    "browserprofile",
    "secret",
    "privatekey",
    "password",
    "session",
}


class SecretFieldDetected(ValueError):
    pass


def _normalized_key(value: str) -> str:
    return re.sub(r"[-_\s]", "", value).casefold()


def sanitize_audit_payload(value: object, *, depth: int = 0) -> object:
    if depth > 8:
        raise ValueError("audit payload exceeds maximum depth")
    if isinstance(value, Mapping):
        if len(value) > 100:
            raise ValueError("audit payload exceeds maximum field count")
        result: dict[str, object] = {}
        for key, item in value.items():
            normalized = _normalized_key(key) if isinstance(key, str) else ""
            if not isinstance(key, str) or any(marker in normalized for marker in SENSITIVE_KEYS):
                raise SecretFieldDetected("sensitive audit field detected")
            result[key] = sanitize_audit_payload(item, depth=depth + 1)
        return result
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        if len(value) > 100:
            raise ValueError("audit payload exceeds maximum item count")
        return [sanitize_audit_payload(item, depth=depth + 1) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError("unsupported audit payload type")


def _canonical_audit_payload(value: object) -> tuple[object, bytes]:
    sanitized = sanitize_audit_payload(value)
    encoded = json.dumps(
        sanitized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    if len(encoded) > 16_384:
        raise ValueError("audit payload exceeds maximum byte size")
    return sanitized, encoded


def canonical_digest(value: object) -> str:
    _, encoded = _canonical_audit_payload(value)
    return hashlib.sha256(encoded).hexdigest()


def validate_audit_context(value: object) -> dict[str, object]:
    sanitized, _ = _canonical_audit_payload(value)
    if not isinstance(sanitized, dict):
        raise TypeError("audit context must be an object")
    return sanitized


@dataclass(frozen=True)
class AuditEventDraft:
    actor_id: UUID | None
    action: str
    entity_type: str
    entity_id: str
    request_id: str
    before: object | None
    after: object | None
    context: object


class AuditService:
    def append(self, session: Session, draft: AuditEventDraft) -> AuditEvent:
        context = validate_audit_context(draft.context)

        event = AuditEvent(
            actor_id=draft.actor_id,
            action=draft.action,
            entity_type=draft.entity_type,
            entity_id=draft.entity_id,
            request_id=draft.request_id,
            before_digest=canonical_digest(draft.before) if draft.before is not None else None,
            after_digest=canonical_digest(draft.after) if draft.after is not None else None,
            context=context,
        )
        session.add(event)
        return event
