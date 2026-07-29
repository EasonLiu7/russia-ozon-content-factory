from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from sqlalchemy import event
from sqlalchemy.orm import Session, ORMExecuteState, sessionmaker, with_loader_criteria

from app.core.database import Base

_TENANT_INFO_KEY = "organization_id"


class CrossTenantSessionUse(RuntimeError):
    """Raised when one transaction attempts to cross its activated tenant."""


def activate_tenant_session(session: Session, organization_id: UUID) -> None:
    current = session.info.get(_TENANT_INFO_KEY)
    if current is not None and current != organization_id:
        raise CrossTenantSessionUse("database session cannot switch organizations")
    session.info[_TENANT_INFO_KEY] = organization_id


def tenant_session_factory(
    source: sessionmaker[Session], organization_id: UUID
) -> sessionmaker[Session]:
    """Clone a factory so every worker-created session starts tenant-scoped."""
    options = dict(source.kw)
    info = dict(options.get("info") or {})
    info[_TENANT_INFO_KEY] = organization_id
    options["info"] = info
    return sessionmaker(**options)


def _tenant_mapped_classes() -> tuple[type[object], ...]:
    return tuple(
        mapper.class_
        for mapper in Base.registry.mappers
        if "organization_id" in mapper.columns
    )


@event.listens_for(Session, "do_orm_execute")
def _scope_orm_statements(execute_state: ORMExecuteState) -> None:
    organization_id = execute_state.session.info.get(_TENANT_INFO_KEY)
    if organization_id is None:
        return
    if execute_state.is_select:
        statement = execute_state.statement
        for mapped_class in _tenant_mapped_classes():
            statement = statement.options(
                with_loader_criteria(
                    mapped_class,
                    lambda entity: entity.organization_id == organization_id,
                    include_aliases=True,
                )
            )
        execute_state.statement = statement
        return
    if execute_state.is_update or execute_state.is_delete:
        mapper = execute_state.bind_mapper
        if mapper is not None and "organization_id" in mapper.columns:
            execute_state.statement = cast(Any, execute_state.statement).where(
                mapper.class_.organization_id == organization_id
            )


@event.listens_for(Session, "before_flush")
def _guard_tenant_mutations(
    session: Session, _flush_context: object, _instances: object
) -> None:
    organization_id = session.info.get(_TENANT_INFO_KEY)
    if organization_id is None:
        return
    for instance in session.new.union(session.dirty).union(session.deleted):
        mapper = getattr(instance, "__mapper__", None)
        if mapper is None or "organization_id" not in mapper.columns:
            continue
        current = getattr(instance, "organization_id")
        if instance in session.new and current is None:
            setattr(instance, "organization_id", organization_id)
            continue
        if current != organization_id:
            raise CrossTenantSessionUse("tenant-owned object is outside the active organization")
