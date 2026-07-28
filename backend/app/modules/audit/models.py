from __future__ import annotations

from datetime import datetime
import re
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, JSON, String, Uuid, event, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, Mapper, mapped_column

from app.core.database import Base

_SHA256_DIGEST = re.compile(r"[0-9a-f]{64}")
_AUDIT_CONTEXT_TYPE = JSON().with_variant(JSONB(), "postgresql")


class AuditEvent(Base):
    __tablename__ = "audit_events"

    organization_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=True
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    actor_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("accounts.id"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(255), nullable=False)
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    before_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    after_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    context: Mapped[dict[str, object]] = mapped_column(
        "metadata", _AUDIT_CONTEXT_TYPE, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@event.listens_for(AuditEvent, "before_insert")
@event.listens_for(AuditEvent, "before_update")
def _validate_audit_context_before_persist(
    _mapper: Mapper[AuditEvent], _connection: Connection, target: AuditEvent
) -> None:
    # Mapper events must not call session APIs; assignment only normalizes validated data.
    from app.modules.audit.service import validate_audit_context

    _validate_digest_shape(target.before_digest)
    _validate_digest_shape(target.after_digest)
    target.context = validate_audit_context(target.context)


def _validate_digest_shape(value: object) -> None:
    # This validates representation only; it cannot prove how a digest was produced.
    if value is not None and (not isinstance(value, str) or _SHA256_DIGEST.fullmatch(value) is None):
        raise ValueError("audit digest must be a lowercase SHA-256 hexadecimal string")
