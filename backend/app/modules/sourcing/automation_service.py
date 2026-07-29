from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.sourcing.automation_models import SourceCollectionRule, SourceCollectionRun
from app.modules.sourcing.rules import CollectionConditions, validate_conditions
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


class SourceRuleError(RuntimeError):
    def __init__(self, code: str, current_version: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.current_version = current_version


@dataclass(frozen=True, slots=True)
class RuleView:
    id: UUID
    name: str
    conditions: CollectionConditions
    enabled: bool
    version: int


@dataclass(frozen=True, slots=True)
class RunView:
    id: UUID
    rule_id: UUID
    rule_version: int
    status: str
    max_items: int
    accepted_count: int
    rejected_count: int


class SourceRuleService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        audit_service: AuditService | None = None,
        organization_id: UUID = INTERNAL_ORGANIZATION_ID,
    ) -> None:
        self._sessions = session_factory
        self._audit = audit_service or AuditService()
        self._organization_id = organization_id

    def create(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        name: str,
        conditions: CollectionConditions,
        idempotency_key: str,
        request_id: str,
    ) -> RuleView:
        try:
            validate_conditions(conditions)
        except ValueError as error:
            raise SourceRuleError(str(error)) from error
        with self._sessions() as session, session.begin():
            replay = session.scalar(
                select(SourceCollectionRule).where(
                    SourceCollectionRule.account_id == account_id,
                    SourceCollectionRule.idempotency_key == idempotency_key,
                )
            )
            if replay is not None:
                if replay.name != name or replay.conditions_json != conditions.to_json():
                    raise SourceRuleError("SOURCE_RULE_IDEMPOTENCY_REUSED")
                return _rule_view(replay)
            rule = SourceCollectionRule(
                organization_id=self._organization_id,
                account_id=account_id,
                name=name,
                conditions_json=conditions.to_json(),
                enabled=True,
                version=1,
                idempotency_key=idempotency_key,
                created_by_account_id=actor_id,
            )
            session.add(rule)
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="sourcing.rule_created",
                    entity_type="source_collection_rule",
                    entity_id=str(rule.id),
                    request_id=request_id,
                    before=None,
                    after={"enabled": True, "version": 1},
                    context={"max_items": conditions.max_items},
                ),
            )
            return _rule_view(rule)

    def list(self, account_id: UUID) -> tuple[RuleView, ...]:
        with self._sessions() as session:
            values = session.scalars(
                select(SourceCollectionRule)
                .where(SourceCollectionRule.account_id == account_id)
                .order_by(SourceCollectionRule.created_at.desc())
            ).all()
            return tuple(_rule_view(value) for value in values)

    def set_enabled(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        rule_id: UUID,
        enabled: bool,
        expected_version: int,
        request_id: str,
    ) -> RuleView:
        with self._sessions() as session, session.begin():
            rule = self._rule(session, account_id, rule_id)
            if rule.version != expected_version:
                raise SourceRuleError("SOURCE_RULE_VERSION_CONFLICT", rule.version)
            before = rule.enabled
            rule.enabled = enabled
            rule.version += 1
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="sourcing.rule_enabled_changed",
                    entity_type="source_collection_rule",
                    entity_id=str(rule.id),
                    request_id=request_id,
                    before={"enabled": before},
                    after={"enabled": enabled, "version": rule.version},
                    context={},
                ),
            )
            session.flush()
            return _rule_view(rule)

    def start_run(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        rule_id: UUID,
        idempotency_key: str,
        request_id: str,
    ) -> RunView:
        with self._sessions() as session, session.begin():
            replay = session.scalar(
                select(SourceCollectionRun).where(
                    SourceCollectionRun.account_id == account_id,
                    SourceCollectionRun.idempotency_key == idempotency_key,
                )
            )
            if replay is not None:
                if replay.rule_id != rule_id:
                    raise SourceRuleError("SOURCE_RUN_IDEMPOTENCY_REUSED")
                return _run_view(replay)
            rule = self._rule(session, account_id, rule_id)
            if not rule.enabled:
                raise SourceRuleError("SOURCE_RULE_DISABLED")
            conditions = CollectionConditions.from_json(rule.conditions_json)
            run = SourceCollectionRun(
                organization_id=self._organization_id,
                account_id=account_id,
                rule_id=rule.id,
                rule_version=rule.version,
                status="WAITING_EXECUTOR",
                max_items=conditions.max_items,
                accepted_count=0,
                rejected_count=0,
                idempotency_key=idempotency_key,
                created_by_account_id=actor_id,
            )
            session.add(run)
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="sourcing.rule_run_started",
                    entity_type="source_collection_run",
                    entity_id=str(run.id),
                    request_id=request_id,
                    before=None,
                    after={"status": run.status, "max_items": run.max_items},
                    context={"rule_id": str(rule.id), "rule_version": rule.version},
                ),
            )
            return _run_view(run)

    def list_runs(self, account_id: UUID) -> tuple[RunView, ...]:
        with self._sessions() as session:
            values = session.scalars(
                select(SourceCollectionRun)
                .where(SourceCollectionRun.account_id == account_id)
                .order_by(SourceCollectionRun.created_at.desc())
            ).all()
            return tuple(_run_view(value) for value in values)

    @staticmethod
    def _rule(session: Session, account_id: UUID, rule_id: UUID) -> SourceCollectionRule:
        value = session.scalar(
            select(SourceCollectionRule).where(
                SourceCollectionRule.account_id == account_id,
                SourceCollectionRule.id == rule_id,
            )
        )
        if value is None:
            raise SourceRuleError("SOURCE_RULE_NOT_FOUND")
        return value


def _rule_view(value: SourceCollectionRule) -> RuleView:
    return RuleView(
        id=value.id,
        name=value.name,
        conditions=CollectionConditions.from_json(value.conditions_json),
        enabled=value.enabled,
        version=value.version,
    )


def _run_view(value: SourceCollectionRun) -> RunView:
    return RunView(
        id=value.id,
        rule_id=value.rule_id,
        rule_version=value.rule_version,
        status=value.status,
        max_items=value.max_items,
        accepted_count=value.accepted_count,
        rejected_count=value.rejected_count,
    )

