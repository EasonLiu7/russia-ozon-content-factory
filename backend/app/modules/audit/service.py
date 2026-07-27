from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.pagination import (
    InvalidPageCursor,
    KeysetCursor,
    decode_keyset_cursor,
    encode_keyset_cursor,
)
from app.modules.audit.models import AuditEvent
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditEntityType, AuditEventPage, AuditEventView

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


_ACTIONS_BY_ENTITY: dict[AuditEntityType, tuple[str, ...]] = {
    AuditEntityType.IMPORT_JOB: (
        "imports.job.created",
        "imports.job.confirmed",
    ),
    AuditEntityType.SKU_PRODUCTION_CONFIG: ("production.config.updated",),
}
_QUANTITY_KEYS = (
    "main",
    "scene",
    "benefit",
    "dimension",
    "usage",
    "package",
    "comparison",
)
_PRODUCTION_STATUSES = frozenset(
    {"PENDING", "SELECTED", "NOT_SELECTED", "INSUFFICIENT_DATA"}
)


class AuditReadService:
    def __init__(self, *, repository: AuditRepository) -> None:
        self._repository = repository

    def list_page(
        self,
        *,
        actor_id: UUID,
        entity_type: AuditEntityType,
        entity_id: UUID,
        limit: int,
        cursor: str | None,
    ) -> AuditEventPage:
        if limit < 1 or limit > 100:
            raise InvalidPageCursor()
        scope_digest = self._scope_digest(
            actor_id=actor_id,
            entity_type=entity_type,
            entity_id=entity_id,
        )
        decoded_cursor = decode_keyset_cursor(cursor) if cursor is not None else None
        if decoded_cursor is not None and not hmac.compare_digest(
            decoded_cursor.scope_digest, scope_digest
        ):
            raise InvalidPageCursor()

        rows = self._repository.list_for_actor_entity(
            actor_id=actor_id,
            entity_type=entity_type.value,
            entity_id=entity_id,
            allowed_actions=_ACTIONS_BY_ENTITY[entity_type],
            limit=limit,
            cursor=decoded_cursor,
        )
        page_rows = rows[:limit]
        items = [self._view(row, entity_type=entity_type) for row in page_rows]
        next_cursor = None
        if len(rows) > limit and page_rows:
            boundary = page_rows[-1]
            next_cursor = encode_keyset_cursor(
                KeysetCursor(
                    created_at=_as_utc(boundary.created_at),
                    id=boundary.id,
                    scope_digest=scope_digest,
                )
            )
        return AuditEventPage(items=items, next_cursor=next_cursor)

    @staticmethod
    def _scope_digest(
        *,
        actor_id: UUID,
        entity_type: AuditEntityType,
        entity_id: UUID,
    ) -> str:
        encoded = json.dumps(
            {
                "actor_id": str(actor_id),
                "entity_id": str(entity_id),
                "entity_type": entity_type.value,
                "resource": "audit-events",
                "version": 1,
            },
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _view(
        event: AuditEvent,
        *,
        entity_type: AuditEntityType,
    ) -> AuditEventView:
        return AuditEventView(
            id=event.id,
            action=event.action,
            entity_type=entity_type,
            entity_id=UUID(event.entity_id),
            request_id=event.request_id,
            before_digest=event.before_digest,
            after_digest=event.after_digest,
            context=_project_context(event.action, event.context),
            created_at=_as_utc(event.created_at),
        )


def _project_context(action: str, context: Mapping[str, object]) -> dict[str, object]:
    if action == "imports.job.created":
        return _project_import_created_context(context)
    if action == "imports.job.confirmed":
        return _project_import_confirmed_context(context)
    if action == "production.config.updated":
        return _project_production_context(context)
    return {}


def _project_import_created_context(context: Mapping[str, object]) -> dict[str, object]:
    result: dict[str, object] = {}
    status = context.get("status")
    if status == "DRAFT":
        result["status"] = status
    return result


def _project_import_confirmed_context(
    context: Mapping[str, object],
) -> dict[str, object]:
    result: dict[str, object] = {}
    status = context.get("status")
    if status == "QUEUED":
        result["status"] = status
    dispatch_generation = context.get("dispatch_generation")
    if type(dispatch_generation) is int and dispatch_generation > 0:
        result["dispatch_generation"] = dispatch_generation
    return result


def _project_production_context(context: Mapping[str, object]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key in ("previous_selection_status", "selection_status"):
        if key not in context:
            continue
        value = context.get(key)
        if value is None or (
            isinstance(value, str) and value in _PRODUCTION_STATUSES
        ):
            result[key] = value
    for key in ("previous_version", "version"):
        if key not in context:
            continue
        value = context.get(key)
        if value is None or (type(value) is int and value >= 0):
            result[key] = value
    quantities = context.get("quantities")
    if isinstance(quantities, Mapping):
        projected_quantities = {
            key: value
            for key in _QUANTITY_KEYS
            if type(value := quantities.get(key)) is int and 0 <= value <= 10
        }
        result["quantities"] = projected_quantities
    quantities_cleared = context.get("quantities_cleared")
    if isinstance(quantities_cleared, bool):
        result["quantities_cleared"] = quantities_cleared
    return result


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
