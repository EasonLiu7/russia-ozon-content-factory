from __future__ import annotations

from uuid import UUID

from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session

from app.core.pagination import KeysetCursor
from app.modules.audit.models import AuditEvent


class AuditRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_actor_entity(
        self,
        *,
        actor_id: UUID,
        entity_type: str,
        entity_id: UUID,
        allowed_actions: tuple[str, ...],
        limit: int,
        cursor: KeysetCursor | None,
    ) -> list[AuditEvent]:
        statement = (
            select(AuditEvent)
            .where(
                AuditEvent.actor_id == actor_id,
                AuditEvent.entity_type == entity_type,
                AuditEvent.entity_id == str(entity_id),
                AuditEvent.action.in_(allowed_actions),
            )
            .order_by(desc(AuditEvent.created_at), desc(AuditEvent.id))
            .limit(limit + 1)
        )
        if cursor is not None:
            statement = statement.where(
                or_(
                    AuditEvent.created_at < cursor.created_at,
                    and_(
                        AuditEvent.created_at == cursor.created_at,
                        AuditEvent.id < cursor.id,
                    ),
                )
            )
        return list(self._session.scalars(statement))
