from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.catalog.models import Sku, SourceProduct
from app.modules.evidence.enums import FactDecisionAction, FactScope, FactStatus
from app.modules.evidence.models import (
    FactCreateCommand,
    FactDecision,
    FactPackage,
    ProductFact,
)
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


class EvidenceServiceError(RuntimeError):
    def __init__(self, code: str, *, current_version: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.current_version = current_version


@dataclass(frozen=True, slots=True)
class CreateFactCommand:
    fact_key: str
    value: str
    normalized_value: str
    unit: str | None
    language: str
    scope: FactScope
    sku_id: UUID | None
    source_kind: str
    source_ref: str
    confidence: float
    high_risk: bool


@dataclass(frozen=True, slots=True)
class FactView:
    id: UUID
    product_id: UUID
    sku_id: UUID | None
    fact_key: str
    value: str
    normalized_value: str
    unit: str | None
    language: str
    scope: FactScope
    source_kind: str
    source_ref: str
    confidence: float
    high_risk: bool
    status: FactStatus
    row_version: int


@dataclass(frozen=True, slots=True)
class FactListView:
    facts: tuple[FactView, ...]
    conflicting_facts: tuple[FactView, ...]


@dataclass(frozen=True, slots=True)
class FactPackageView:
    id: UUID
    product_id: UUID
    version: int
    digest: str
    payload: dict[str, object]


class EvidenceService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        audit_service: AuditService | None = None,
        organization_id: UUID = INTERNAL_ORGANIZATION_ID,
    ) -> None:
        self._session_factory = session_factory
        self._audit = audit_service or AuditService()
        self._organization_id = organization_id

    def create_fact(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        product_id: UUID,
        idempotency_key: str,
        request_id: str,
        command: CreateFactCommand,
    ) -> FactView:
        request_digest = _digest(
            {
                "product_id": str(product_id),
                "fact_key": command.fact_key,
                "value": command.value,
                "normalized_value": command.normalized_value,
                "unit": command.unit,
                "language": command.language,
                "scope": command.scope.value,
                "sku_id": None if command.sku_id is None else str(command.sku_id),
                "source_kind": command.source_kind,
                "source_ref": command.source_ref,
                "confidence": command.confidence,
                "high_risk": command.high_risk,
            }
        )
        with self._session_factory() as session, session.begin():
            replay = session.scalar(
                select(FactCreateCommand).where(
                    FactCreateCommand.account_id == account_id,
                    FactCreateCommand.idempotency_key == idempotency_key,
                )
            )
            if replay is not None:
                if replay.request_digest != request_digest:
                    raise EvidenceServiceError("FACT_IDEMPOTENCY_KEY_REUSED")
                fact = session.scalar(
                    select(ProductFact).where(
                        ProductFact.account_id == account_id,
                        ProductFact.id == replay.fact_id,
                    )
                )
                if fact is None:
                    raise EvidenceServiceError("FACT_CONTRACT_INVALID")
                return _view(fact)
            self._require_product(session, account_id=account_id, product_id=product_id)
            self._validate_command(
                session, account_id=account_id, product_id=product_id, command=command
            )
            fact = ProductFact(
                organization_id=self._organization_id,
                account_id=account_id,
                source_product_id=product_id,
                sku_id=command.sku_id,
                fact_key=command.fact_key,
                value_text=command.value,
                normalized_value=command.normalized_value,
                unit=command.unit,
                language=command.language,
                scope=command.scope,
                source_kind=command.source_kind,
                source_ref=command.source_ref,
                confidence=command.confidence,
                high_risk=command.high_risk,
                status=FactStatus.PENDING,
            )
            session.add(fact)
            session.flush()
            session.add(
                FactCreateCommand(
                    account_id=account_id,
                    idempotency_key=idempotency_key,
                    request_digest=request_digest,
                    fact_id=fact.id,
                )
            )
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="evidence.fact_created",
                    entity_type="product_fact",
                    entity_id=str(fact.id),
                    request_id=request_id,
                    before=None,
                    after={"status": fact.status.value, "row_version": fact.row_version},
                    context={
                        "product_id": str(product_id),
                        "fact_key": command.fact_key,
                        "scope": command.scope.value,
                    },
                ),
            )
            session.flush()
            return _view(fact)

    def list_facts(self, *, account_id: UUID, product_id: UUID) -> FactListView:
        with self._session_factory() as session:
            self._require_product(session, account_id=account_id, product_id=product_id)
            facts = list(
                session.scalars(
                    select(ProductFact)
                    .where(
                        ProductFact.account_id == account_id,
                        ProductFact.source_product_id == product_id,
                    )
                    .order_by(ProductFact.created_at, ProductFact.id)
                ).all()
            )
            conflicting_ids = _conflicting_ids(facts)
            views = tuple(_view(fact) for fact in facts)
            return FactListView(
                facts=views,
                conflicting_facts=tuple(item for item in views if item.id in conflicting_ids),
            )

    def decide_fact(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        product_id: UUID,
        fact_id: UUID,
        action: FactDecisionAction,
        expected_version: int,
        reason: str,
        request_id: str,
    ) -> FactView:
        if action is FactDecisionAction.SELECT:
            raise EvidenceServiceError("FACT_DECISION_INVALID")
        with self._session_factory() as session, session.begin():
            fact = self._fact(
                session,
                account_id=account_id,
                product_id=product_id,
                fact_id=fact_id,
                for_update=True,
            )
            self._require_version(fact, expected_version)
            target = (
                FactStatus.CONFIRMED
                if action is FactDecisionAction.CONFIRM
                else FactStatus.REJECTED
            )
            self._apply_decision(
                session,
                fact=fact,
                actor_id=actor_id,
                action=action,
                target=target,
                reason=reason,
            )
            self._append_audit(
                session,
                actor_id=actor_id,
                fact=fact,
                action="evidence.fact_decided",
                request_id=request_id,
            )
            session.flush()
            return _view(fact)

    def resolve_conflict(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        product_id: UUID,
        chosen_fact_id: UUID,
        competing_fact_ids: tuple[UUID, ...],
        expected_versions: dict[UUID, int],
        reason: str,
        request_id: str,
    ) -> FactView:
        if not competing_fact_ids or chosen_fact_id in competing_fact_ids:
            raise EvidenceServiceError("FACT_CONFLICT_SELECTION_INVALID")
        ids = (chosen_fact_id, *competing_fact_ids)
        with self._session_factory() as session, session.begin():
            facts = [
                self._fact(
                    session,
                    account_id=account_id,
                    product_id=product_id,
                    fact_id=fact_id,
                    for_update=True,
                )
                for fact_id in ids
            ]
            chosen = facts[0]
            group = _group_key(chosen)
            if any(_group_key(item) != group for item in facts[1:]):
                raise EvidenceServiceError("FACT_CONFLICT_SELECTION_INVALID")
            if len({item.normalized_value for item in facts}) < 2:
                raise EvidenceServiceError("FACT_CONFLICT_SELECTION_INVALID")
            for fact in facts:
                expected = expected_versions.get(fact.id)
                if expected is None:
                    raise EvidenceServiceError("FACT_CONFLICT_SELECTION_INVALID")
                self._require_version(fact, expected)
            self._apply_decision(
                session,
                fact=chosen,
                actor_id=actor_id,
                action=FactDecisionAction.SELECT,
                target=FactStatus.CONFIRMED,
                reason=reason,
            )
            for fact in facts[1:]:
                self._apply_decision(
                    session,
                    fact=fact,
                    actor_id=actor_id,
                    action=FactDecisionAction.REJECT,
                    target=FactStatus.REJECTED,
                    reason=reason,
                )
            self._append_audit(
                session,
                actor_id=actor_id,
                fact=chosen,
                action="evidence.conflict_resolved",
                request_id=request_id,
            )
            session.flush()
            return _view(chosen)

    def freeze_package(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        product_id: UUID,
        idempotency_key: str,
        request_id: str,
    ) -> FactPackageView:
        with self._session_factory() as session, session.begin():
            self._require_product(session, account_id=account_id, product_id=product_id)
            replay = session.scalar(
                select(FactPackage).where(
                    FactPackage.account_id == account_id,
                    FactPackage.idempotency_key == idempotency_key,
                )
            )
            if replay is not None:
                if replay.source_product_id != product_id:
                    raise EvidenceServiceError("FACT_IDEMPOTENCY_KEY_REUSED")
                return _package_view(replay)
            facts = list(
                session.scalars(
                    select(ProductFact)
                    .where(
                        ProductFact.account_id == account_id,
                        ProductFact.source_product_id == product_id,
                    )
                    .order_by(ProductFact.fact_key, ProductFact.sku_id, ProductFact.id)
                    .with_for_update()
                ).all()
            )
            if any(
                fact.high_risk and fact.status is FactStatus.PENDING for fact in facts
            ):
                raise EvidenceServiceError("FACT_PACKAGE_UNCONFIRMED_HIGH_RISK")
            if _conflicting_ids(facts):
                raise EvidenceServiceError("FACT_PACKAGE_CONFLICT_BLOCKED")
            confirmed = [fact for fact in facts if fact.status is FactStatus.CONFIRMED]
            if not confirmed:
                raise EvidenceServiceError("FACT_PACKAGE_EMPTY")
            payload: dict[str, object] = {
                "schema_version": "1.0",
                "product_id": str(product_id),
                "facts": [_fact_payload(fact) for fact in confirmed],
            }
            digest = _digest(payload)
            version = (
                session.scalar(
                    select(func.max(FactPackage.version)).where(
                        FactPackage.account_id == account_id,
                        FactPackage.source_product_id == product_id,
                    )
                )
                or 0
            ) + 1
            package = FactPackage(
                organization_id=self._organization_id,
                account_id=account_id,
                source_product_id=product_id,
                version=version,
                digest=digest,
                payload_json=payload,
                idempotency_key=idempotency_key,
                created_by_account_id=actor_id,
            )
            session.add(package)
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="evidence.fact_package_frozen",
                    entity_type="fact_package",
                    entity_id=str(package.id),
                    request_id=request_id,
                    before=None,
                    after={"version": version, "digest": digest},
                    context={"product_id": str(product_id), "fact_count": len(confirmed)},
                ),
            )
            session.flush()
            return _package_view(package)

    def list_packages(
        self, *, account_id: UUID, product_id: UUID
    ) -> tuple[FactPackageView, ...]:
        """Return frozen fact versions available to downstream content workflows."""
        with self._session_factory() as session:
            self._require_product(session, account_id=account_id, product_id=product_id)
            packages = session.scalars(
                select(FactPackage)
                .where(
                    FactPackage.account_id == account_id,
                    FactPackage.source_product_id == product_id,
                )
                .order_by(FactPackage.version.desc(), FactPackage.created_at.desc())
            ).all()
            return tuple(_package_view(package) for package in packages)

    @staticmethod
    def _require_product(
        session: Session, *, account_id: UUID, product_id: UUID
    ) -> SourceProduct:
        product = session.scalar(
            select(SourceProduct).where(
                SourceProduct.account_id == account_id,
                SourceProduct.id == product_id,
            )
        )
        if product is None:
            raise EvidenceServiceError("FACT_PRODUCT_NOT_FOUND")
        return product

    @staticmethod
    def _validate_command(
        session: Session,
        *,
        account_id: UUID,
        product_id: UUID,
        command: CreateFactCommand,
    ) -> None:
        if (
            not command.fact_key.strip()
            or not command.value.strip()
            or not command.normalized_value.strip()
            or not command.source_ref.strip()
            or command.confidence < 0
            or command.confidence > 1
        ):
            raise EvidenceServiceError("FACT_CONTRACT_INVALID")
        if command.scope is FactScope.PRODUCT and command.sku_id is not None:
            raise EvidenceServiceError("FACT_SCOPE_INVALID")
        if command.scope is FactScope.SKU:
            if command.sku_id is None:
                raise EvidenceServiceError("FACT_SCOPE_INVALID")
            sku = session.scalar(
                select(Sku.id).where(
                    Sku.account_id == account_id,
                    Sku.source_product_id == product_id,
                    Sku.id == command.sku_id,
                )
            )
            if sku is None:
                raise EvidenceServiceError("FACT_SCOPE_INVALID")

    @staticmethod
    def _fact(
        session: Session,
        *,
        account_id: UUID,
        product_id: UUID,
        fact_id: UUID,
        for_update: bool,
    ) -> ProductFact:
        statement = select(ProductFact).where(
            ProductFact.account_id == account_id,
            ProductFact.source_product_id == product_id,
            ProductFact.id == fact_id,
        )
        if for_update:
            statement = statement.with_for_update()
        fact = session.scalar(statement)
        if fact is None:
            raise EvidenceServiceError("FACT_NOT_FOUND")
        return fact

    @staticmethod
    def _require_version(fact: ProductFact, expected: int) -> None:
        if fact.row_version != expected:
            raise EvidenceServiceError(
                "FACT_VERSION_CONFLICT", current_version=fact.row_version
            )

    def _apply_decision(
        self,
        session: Session,
        *,
        fact: ProductFact,
        actor_id: UUID,
        action: FactDecisionAction,
        target: FactStatus,
        reason: str,
    ) -> None:
        before = fact.row_version
        fact.status = target
        fact.row_version += 1
        session.add(
            FactDecision(
                organization_id=self._organization_id,
                account_id=fact.account_id,
                fact_id=fact.id,
                actor_id=actor_id,
                action=action,
                reason=reason.strip(),
                before_version=before,
                after_version=fact.row_version,
            )
        )

    def _append_audit(
        self,
        session: Session,
        *,
        actor_id: UUID,
        fact: ProductFact,
        action: str,
        request_id: str,
    ) -> None:
        self._audit.append(
            session,
            AuditEventDraft(
                actor_id=actor_id,
                action=action,
                entity_type="product_fact",
                entity_id=str(fact.id),
                request_id=request_id,
                before=None,
                after={"status": fact.status.value, "row_version": fact.row_version},
                context={
                    "product_id": str(fact.source_product_id),
                    "fact_key": fact.fact_key,
                    "scope": fact.scope.value,
                },
            ),
        )


def _view(fact: ProductFact) -> FactView:
    return FactView(
        id=fact.id,
        product_id=fact.source_product_id,
        sku_id=fact.sku_id,
        fact_key=fact.fact_key,
        value=fact.value_text,
        normalized_value=fact.normalized_value,
        unit=fact.unit,
        language=fact.language,
        scope=fact.scope,
        source_kind=fact.source_kind,
        source_ref=fact.source_ref,
        confidence=fact.confidence,
        high_risk=fact.high_risk,
        status=fact.status,
        row_version=fact.row_version,
    )


def _group_key(fact: ProductFact) -> tuple[str, UUID | None, str | None]:
    return fact.fact_key, fact.sku_id, fact.unit


def _conflicting_ids(facts: list[ProductFact]) -> set[UUID]:
    groups: dict[tuple[str, UUID | None, str | None], list[ProductFact]] = {}
    for fact in facts:
        if fact.status is FactStatus.CONFIRMED:
            groups.setdefault(_group_key(fact), []).append(fact)
    result: set[UUID] = set()
    for items in groups.values():
        if len({item.normalized_value for item in items}) > 1:
            result.update(item.id for item in items)
    return result


def _fact_payload(fact: ProductFact) -> dict[str, object]:
    return {
        "fact_id": str(fact.id),
        "fact_key": fact.fact_key,
        "value": fact.value_text,
        "normalized_value": fact.normalized_value,
        "unit": fact.unit,
        "language": fact.language,
        "scope": fact.scope.value,
        "sku_id": None if fact.sku_id is None else str(fact.sku_id),
        "source_kind": fact.source_kind,
        "source_ref": fact.source_ref,
        "confidence": fact.confidence,
        "high_risk": fact.high_risk,
        "fact_version": fact.row_version,
    }


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _package_view(package: FactPackage) -> FactPackageView:
    return FactPackageView(
        id=package.id,
        product_id=package.source_product_id,
        version=package.version,
        digest=package.digest,
        payload=dict(package.payload_json),
    )

