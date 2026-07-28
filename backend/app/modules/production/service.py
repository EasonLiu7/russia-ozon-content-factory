from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, cast
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.production.enums import ProductionErrorCode, ProductionSelectionStatus
from app.modules.production.evidence import (
    DimensionEvidence,
    detect_dimension_evidence,
    evidence_is_current,
)
from app.modules.production.models import SkuProductionConfig
from app.modules.production.repository import ProductionRepository, SkuContext
from app.modules.production.rules import (
    ImageQuantities,
    ProductionRuleError,
    ProductionTarget,
    SkuEligibility,
    ValidatedProductionTarget,
    validate_target,
)
from app.modules.tenancy.session_scope import activate_tenant_session

_DIMENSION_EVIDENCE_STALE = "DIMENSION_EVIDENCE_STALE"
_EXPECTED_VERSION_INVALID = "_PRODUCTION_EXPECTED_VERSION_INVALID"
_BATCH_COMMAND_INVALID = "_PRODUCTION_BATCH_COMMAND_INVALID"
_COMMAND_OPERATION = "configure_one"
_BATCH_COMMAND_OPERATION = "configure_batch"
_IDEMPOTENCY_CONSTRAINT = "uq_production_config_commands_org_account_key"


class ProductionServiceError(RuntimeError):
    def __init__(self, code: ProductionErrorCode | str, current_version: int | None = None) -> None:
        self.code = code.value if isinstance(code, ProductionErrorCode) else code
        self.current_version = current_version
        super().__init__(self.code)


@dataclass(frozen=True, slots=True)
class ConfigureCommand:
    expected_version: int
    target: ProductionTarget


@dataclass(frozen=True, slots=True)
class BatchConfigureItemCommand:
    sku_id: UUID
    command: ConfigureCommand


@dataclass(frozen=True, slots=True)
class BatchConfigureCommand:
    items: tuple[BatchConfigureItemCommand, ...]


@dataclass(frozen=True, slots=True)
class ConfigView:
    version: int
    selection_status: ProductionSelectionStatus
    quantities: ImageQuantities
    dimension_evidence_snapshot_id: UUID | None
    dimension_evidence_digest: str | None
    requires_revalidation: bool
    blockers: tuple[str, ...]
    insufficient_reason: str | None = None


@dataclass(frozen=True, slots=True)
class ConfigureResult:
    config: ConfigView
    quantities_cleared: bool


@dataclass(frozen=True, slots=True)
class BatchItemResult:
    sku_id: UUID
    result: ConfigureResult | None
    error_code: str | None
    current_version: int | None

    @property
    def status(self) -> Literal["SUCCEEDED", "FAILED"]:
        return "SUCCEEDED" if self.result is not None else "FAILED"

    @classmethod
    def failed(cls, sku_id: UUID, error: ProductionServiceError) -> BatchItemResult:
        return cls(
            sku_id=sku_id,
            result=None,
            error_code=error.code,
            current_version=error.current_version,
        )

    @classmethod
    def succeeded(cls, sku_id: UUID, result: ConfigureResult) -> BatchItemResult:
        return cls(sku_id=sku_id, result=result, error_code=None, current_version=None)


@dataclass(frozen=True, slots=True)
class BatchConfigureResult:
    items: tuple[BatchItemResult, ...]


@dataclass(frozen=True, slots=True)
class ProductSkuView:
    sku_id: UUID
    supplier_sku_id: str | None
    supplier_sku_name_zh: str | None
    attributes: tuple[dict[str, str], ...]
    lifecycle_status: str
    identity_needs_review: bool
    has_confirmed_snapshot: bool
    config: ConfigView


@dataclass(frozen=True, slots=True)
class ProductSkuListView:
    source_product_id: UUID
    skus: tuple[ProductSkuView, ...]


class _IdempotencyReservationConflict(RuntimeError):
    pass


class ProductionConfigService:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        audit_service: AuditService | None = None,
        organization_id: UUID | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._audit = audit_service or AuditService()
        self._organization_id = organization_id

    def _activate_tenant(self, session: Session) -> None:
        if self._organization_id is not None:
            activate_tenant_session(session, self._organization_id)

    def get_product_skus(
        self, *, account_id: UUID, source_product_id: UUID
    ) -> ProductSkuListView:
        with self._session_factory() as session:
            self._activate_tenant(session)
            contexts = ProductionRepository(session).product_skus(
                account_id=account_id,
                source_product_id=source_product_id,
            )
            return ProductSkuListView(
                source_product_id=source_product_id,
                skus=tuple(self._product_sku_view(context) for context in contexts),
            )

    def configure_one(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        sku_id: UUID,
        idempotency_key: str,
        request_id: str,
        command: ConfigureCommand,
    ) -> ConfigureResult:
        self._validate_command(command)
        request_digest = _request_digest(sku_id=sku_id, command=command)
        try:
            with self._session_factory.begin() as session:
                self._activate_tenant(session)
                repository = ProductionRepository(session)
                existing = repository.command_by_key(
                    account_id=account_id,
                    idempotency_key=idempotency_key,
                )
                if existing is not None:
                    return _replay_command(existing.request_digest, existing.response_json, request_digest)
                try:
                    reservation = repository.reserve_command(
                        account_id=account_id,
                        idempotency_key=idempotency_key,
                        operation=_COMMAND_OPERATION,
                        request_digest=request_digest,
                    )
                except IntegrityError as error:
                    if _is_idempotency_constraint_violation(error):
                        raise _IdempotencyReservationConflict() from error
                    raise

                result = self._configure_one_in_current_transaction(
                    session=session,
                    repository=repository,
                    account_id=account_id,
                    actor_id=actor_id,
                    sku_id=sku_id,
                    request_id=request_id,
                    command=command,
                )
                repository.finalize_command(
                    account_id=account_id,
                    command_id=reservation.id,
                    response_json=_result_payload(result),
                )
                session.flush()
                return result
        except _IdempotencyReservationConflict:
            return self._replay_after_reservation_race(
                account_id=account_id,
                idempotency_key=idempotency_key,
                request_digest=request_digest,
            )

    def configure_batch(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        idempotency_key: str,
        request_id: str,
        command: BatchConfigureCommand,
    ) -> BatchConfigureResult:
        self._validate_batch_command(command)
        request_digest = _batch_request_digest(command)
        try:
            with self._session_factory.begin() as session:
                self._activate_tenant(session)
                repository = ProductionRepository(session)
                existing = repository.command_by_key(
                    account_id=account_id,
                    idempotency_key=idempotency_key,
                )
                if existing is not None:
                    return _replay_batch_command(
                        existing.request_digest,
                        existing.response_json,
                        request_digest,
                    )
                try:
                    reservation = repository.reserve_command(
                        account_id=account_id,
                        idempotency_key=idempotency_key,
                        operation=_BATCH_COMMAND_OPERATION,
                        request_digest=request_digest,
                    )
                    session.flush()
                except IntegrityError as error:
                    if _is_idempotency_constraint_violation(error):
                        raise _IdempotencyReservationConflict() from error
                    raise
                results: list[BatchItemResult] = []
                for item in command.items:
                    try:
                        with session.begin_nested():
                            result = self._configure_one_in_current_transaction(
                                session=session,
                                repository=repository,
                                account_id=account_id,
                                actor_id=actor_id,
                                sku_id=item.sku_id,
                                request_id=request_id,
                                command=item.command,
                            )
                            results.append(BatchItemResult.succeeded(item.sku_id, result))
                    except ProductionServiceError as error:
                        results.append(BatchItemResult.failed(item.sku_id, error))
                batch_result = BatchConfigureResult(items=tuple(results))
                repository.finalize_command(
                    account_id=account_id,
                    command_id=reservation.id,
                    response_json=_batch_result_payload(batch_result),
                )
                session.flush()
                return batch_result
        except _IdempotencyReservationConflict:
            return self._replay_batch_after_reservation_race(
                account_id=account_id,
                idempotency_key=idempotency_key,
                request_digest=request_digest,
            )

    def _replay_after_reservation_race(
        self, *, account_id: UUID, idempotency_key: str, request_digest: str
    ) -> ConfigureResult:
        with self._session_factory() as session:
            self._activate_tenant(session)
            existing = ProductionRepository(session).command_by_key(
                account_id=account_id,
                idempotency_key=idempotency_key,
            )
            if existing is None:
                raise RuntimeError("idempotency command disappeared after unique conflict")
            return _replay_command(existing.request_digest, existing.response_json, request_digest)

    def _replay_batch_after_reservation_race(
        self, *, account_id: UUID, idempotency_key: str, request_digest: str
    ) -> BatchConfigureResult:
        with self._session_factory() as session:
            self._activate_tenant(session)
            existing = ProductionRepository(session).command_by_key(
                account_id=account_id,
                idempotency_key=idempotency_key,
            )
            if existing is None:
                raise RuntimeError("idempotency command disappeared after unique conflict")
            return _replay_batch_command(
                existing.request_digest,
                existing.response_json,
                request_digest,
            )

    @staticmethod
    def _validate_command(command: ConfigureCommand) -> None:
        if (
            not isinstance(command.expected_version, int)
            or isinstance(command.expected_version, bool)
            or command.expected_version < 0
        ):
            raise ProductionServiceError(_EXPECTED_VERSION_INVALID)

    @classmethod
    def _validate_batch_command(cls, command: BatchConfigureCommand) -> None:
        if not 1 <= len(command.items) <= 100:
            raise ProductionServiceError(_BATCH_COMMAND_INVALID)
        sku_ids = [item.sku_id for item in command.items]
        if len(sku_ids) != len(set(sku_ids)):
            raise ProductionServiceError(_BATCH_COMMAND_INVALID)
        for item in command.items:
            cls._validate_command(item.command)

    def _configure_one_in_current_transaction(
        self,
        *,
        session: Session,
        repository: ProductionRepository,
        account_id: UUID,
        actor_id: UUID,
        sku_id: UUID,
        request_id: str,
        command: ConfigureCommand,
    ) -> ConfigureResult:
        context = repository.sku_context(
            account_id=account_id,
            sku_id=sku_id,
            for_update=True,
        )
        if context is None:
            raise ProductionServiceError(ProductionErrorCode.NOT_FOUND)
        self._require_expected_version(context.config, command.expected_version)
        evidence = _current_evidence(context)
        try:
            validated = validate_target(
                target=command.target,
                eligibility=_eligibility(context),
                evidence=evidence,
            )
        except ProductionRuleError as error:
            raise ProductionServiceError(error.code) from error
        before = _audit_projection(context.config)
        config = self._persist_target(
            repository=repository,
            context=context,
            expected_version=command.expected_version,
            validated=validated,
        )
        result = ConfigureResult(
            config=_config_view(config=config, evidence=evidence),
            quantities_cleared=validated.quantities_cleared,
        )
        self._audit.append(
            session,
            AuditEventDraft(
                actor_id=actor_id,
                action="production.config.updated",
                entity_type="sku_production_config",
                entity_id=str(sku_id),
                request_id=request_id,
                before=before,
                after=_audit_projection(config),
                context=_audit_context(
                    before=before,
                    after=_audit_projection(config),
                    quantities_cleared=validated.quantities_cleared,
                ),
            ),
        )
        return result

    @staticmethod
    def _require_expected_version(
        config: SkuProductionConfig | None, expected_version: int
    ) -> None:
        current_version = 0 if config is None else config.row_version
        if current_version != expected_version:
            raise ProductionServiceError(
                ProductionErrorCode.VERSION_CONFLICT,
                current_version=current_version,
            )

    @staticmethod
    def _persist_target(
        *,
        repository: ProductionRepository,
        context: SkuContext,
        expected_version: int,
        validated: ValidatedProductionTarget,
    ) -> SkuProductionConfig:
        values = _config_values(validated)
        if context.config is None:
            config = SkuProductionConfig(
                sku_id=context.sku.id,
                account_id=context.sku.account_id,
                source_product_id=context.sku.source_product_id,
                row_version=1,
                **values,
            )
            return repository.create_config(config)
        updated = repository.compare_and_swap_config(
            account_id=context.sku.account_id,
            sku_id=context.sku.id,
            expected_version=expected_version,
            values=values,
        )
        if updated is not None:
            return updated
        current = repository.config_by_sku(
            account_id=context.sku.account_id,
            sku_id=context.sku.id,
        )
        raise ProductionServiceError(
            ProductionErrorCode.VERSION_CONFLICT,
            current_version=None if current is None else current.row_version,
        )

    @staticmethod
    def _product_sku_view(context: SkuContext) -> ProductSkuView:
        return ProductSkuView(
            sku_id=context.sku.id,
            supplier_sku_id=context.sku.supplier_sku_id,
            supplier_sku_name_zh=(
                None if context.snapshot_sku is None else context.snapshot_sku.supplier_sku_name_zh
            ),
            attributes=_sku_attributes(context),
            lifecycle_status=context.sku.lifecycle_status.value,
            identity_needs_review=context.sku.identity_needs_review,
            has_confirmed_snapshot=context.snapshot is not None,
            config=_config_view(config=context.config, evidence=_current_evidence(context)),
        )


def _sku_attributes(context: SkuContext) -> tuple[dict[str, str], ...]:
    if context.snapshot_sku is None:
        return ()
    attributes: list[dict[str, str]] = []
    for attribute in context.snapshot_sku.attributes_json:
        name = attribute.get("name_zh")
        value = attribute.get("value_zh")
        if isinstance(name, str) and isinstance(value, str):
            attributes.append({"name_zh": name, "value_zh": value})
    return tuple(attributes)


def _request_digest(*, sku_id: UUID, command: ConfigureCommand) -> str:
    payload = {
        "operation": _COMMAND_OPERATION,
        "sku_id": str(sku_id),
        "expected_version": command.expected_version,
        "target": _target_payload(command.target),
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _batch_request_digest(command: BatchConfigureCommand) -> str:
    payload = {
        "operation": _BATCH_COMMAND_OPERATION,
        "items": [
            {
                "sku_id": str(item.sku_id),
                "expected_version": item.command.expected_version,
                "target": _target_payload(item.command.target),
            }
            for item in command.items
        ],
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _target_payload(target: ProductionTarget) -> dict[str, object]:
    return {
        "selection_status": target.status.value,
        "quantities": _quantities_payload(target.quantities),
        "insufficient_reason": target.insufficient_reason.strip()
        if isinstance(target.insufficient_reason, str)
        else None,
    }


def _quantities_payload(quantities: ImageQuantities) -> dict[str, int]:
    return {
        "main": quantities.main,
        "scene": quantities.scene,
        "benefit": quantities.benefit,
        "dimension": quantities.dimension,
        "usage": quantities.usage,
        "package": quantities.package,
        "comparison": quantities.comparison,
    }


def _eligibility(context: SkuContext) -> SkuEligibility:
    return SkuEligibility(
        lifecycle_status=context.sku.lifecycle_status,
        identity_needs_review=context.sku.identity_needs_review,
        has_confirmed_snapshot=context.snapshot is not None,
    )


def _current_evidence(context: SkuContext) -> DimensionEvidence | None:
    if context.snapshot is None or context.snapshot_sku is None:
        return None
    return detect_dimension_evidence(
        account_id=context.sku.account_id,
        source_product_id=context.sku.source_product_id,
        sku_id=context.sku.id,
        snapshot_id=context.snapshot.id,
        attributes=cast(list[Mapping[str, object]], context.snapshot_sku.attributes_json),
    )


def _config_values(validated: ValidatedProductionTarget) -> dict[str, object]:
    evidence = validated.dimension_evidence
    return {
        "selection_status": validated.status,
        "main_count": validated.quantities.main,
        "scene_count": validated.quantities.scene,
        "benefit_count": validated.quantities.benefit,
        "dimension_count": validated.quantities.dimension,
        "usage_count": validated.quantities.usage,
        "package_count": validated.quantities.package,
        "comparison_count": validated.quantities.comparison,
        "insufficient_reason": validated.insufficient_reason,
        "dimension_evidence_snapshot_id": None if evidence is None else evidence.snapshot_id,
        "dimension_evidence_digest": None if evidence is None else evidence.digest,
    }


def _config_view(
    *, config: SkuProductionConfig | None, evidence: DimensionEvidence | None
) -> ConfigView:
    if config is None:
        return ConfigView(
            version=0,
            selection_status=ProductionSelectionStatus.PENDING,
            quantities=ImageQuantities(),
            dimension_evidence_snapshot_id=None,
            dimension_evidence_digest=None,
            requires_revalidation=False,
            blockers=(),
            insufficient_reason=None,
        )
    quantities = ImageQuantities(
        main=config.main_count,
        scene=config.scene_count,
        benefit=config.benefit_count,
        dimension=config.dimension_count,
        usage=config.usage_count,
        package=config.package_count,
        comparison=config.comparison_count,
    )
    requires_revalidation = (
        quantities.dimension > 0
        and (
            config.dimension_evidence_snapshot_id is None
            or config.dimension_evidence_digest is None
            or evidence is None
            or not evidence_is_current(
                stored_snapshot_id=config.dimension_evidence_snapshot_id,
                stored_digest=config.dimension_evidence_digest,
                current_snapshot_id=evidence.snapshot_id,
                current_evidence=evidence,
            )
        )
    )
    return ConfigView(
        version=config.row_version,
        selection_status=ProductionSelectionStatus(config.selection_status),
        quantities=quantities,
        dimension_evidence_snapshot_id=config.dimension_evidence_snapshot_id,
        dimension_evidence_digest=config.dimension_evidence_digest,
        requires_revalidation=requires_revalidation,
        blockers=(_DIMENSION_EVIDENCE_STALE,) if requires_revalidation else (),
        insufficient_reason=config.insufficient_reason,
    )


def _audit_projection(config: SkuProductionConfig | None) -> dict[str, object] | None:
    if config is None:
        return None
    return {
        "selection_status": str(config.selection_status),
        "version": config.row_version,
        "quantities": {
            "main": config.main_count,
            "scene": config.scene_count,
            "benefit": config.benefit_count,
            "dimension": config.dimension_count,
            "usage": config.usage_count,
            "package": config.package_count,
            "comparison": config.comparison_count,
        },
        "dimension_evidence_snapshot_id": (
            None
            if config.dimension_evidence_snapshot_id is None
            else str(config.dimension_evidence_snapshot_id)
        ),
        "dimension_evidence_digest": config.dimension_evidence_digest,
    }


def _audit_context(
    *,
    before: dict[str, object] | None,
    after: dict[str, object] | None,
    quantities_cleared: bool,
) -> dict[str, object]:
    assert after is not None
    return {
        "previous_selection_status": None if before is None else before["selection_status"],
        "selection_status": after["selection_status"],
        "previous_version": None if before is None else before["version"],
        "version": after["version"],
        "quantities": after["quantities"],
        "quantities_cleared": quantities_cleared,
        "dimension_evidence_snapshot_id": after["dimension_evidence_snapshot_id"],
        "dimension_evidence_digest": after["dimension_evidence_digest"],
    }


def _result_payload(result: ConfigureResult) -> dict[str, object]:
    config = result.config
    return {
        "version": config.version,
        "selection_status": config.selection_status.value,
        "quantities": _quantities_payload(config.quantities),
        "insufficient_reason": config.insufficient_reason,
        "dimension_evidence_snapshot_id": (
            None
            if config.dimension_evidence_snapshot_id is None
            else str(config.dimension_evidence_snapshot_id)
        ),
        "dimension_evidence_digest": config.dimension_evidence_digest,
        "requires_revalidation": config.requires_revalidation,
        "blockers": list(config.blockers),
        "quantities_cleared": result.quantities_cleared,
    }


def _batch_result_payload(result: BatchConfigureResult) -> dict[str, object]:
    return {
        "items": [
            {
                "sku_id": str(item.sku_id),
                "status": item.status,
                "result": None if item.result is None else _result_payload(item.result),
                "error_code": item.error_code,
                "current_version": item.current_version,
            }
            for item in result.items
        ]
    }


def _replay_command(
    stored_digest: str, response_json: Mapping[str, object], request_digest: str
) -> ConfigureResult:
    if stored_digest != request_digest:
        raise ProductionServiceError(ProductionErrorCode.IDEMPOTENCY_KEY_REUSED)
    return _result_from_payload(response_json)


def _replay_batch_command(
    stored_digest: str, response_json: Mapping[str, object], request_digest: str
) -> BatchConfigureResult:
    if stored_digest != request_digest:
        raise ProductionServiceError(ProductionErrorCode.IDEMPOTENCY_KEY_REUSED)
    raw_items = response_json.get("items")
    if not isinstance(raw_items, list):
        raise RuntimeError("stored production command response is invalid")
    items: list[BatchItemResult] = []
    for raw_item in raw_items:
        if not isinstance(raw_item, Mapping):
            raise RuntimeError("stored production command response is invalid")
        raw_result = raw_item.get("result")
        raw_status = raw_item.get("status")
        raw_error_code = raw_item.get("error_code")
        raw_current_version = raw_item.get("current_version")
        if raw_result is None:
            if raw_status != "FAILED" or not isinstance(raw_error_code, str):
                raise RuntimeError("stored production command response is invalid")
            if raw_current_version is not None and (
                not isinstance(raw_current_version, int) or isinstance(raw_current_version, bool)
            ):
                raise RuntimeError("stored production command response is invalid")
            items.append(
                BatchItemResult(
                    sku_id=UUID(_required_str(raw_item, "sku_id")),
                    result=None,
                    error_code=raw_error_code,
                    current_version=raw_current_version,
                )
            )
            continue
        if (
            raw_status != "SUCCEEDED"
            or not isinstance(raw_result, Mapping)
            or raw_error_code is not None
            or raw_current_version is not None
        ):
            raise RuntimeError("stored production command response is invalid")
        items.append(
            BatchItemResult(
                sku_id=UUID(_required_str(raw_item, "sku_id")),
                result=_result_from_payload(raw_result),
                error_code=None,
                current_version=None,
            )
        )
    return BatchConfigureResult(items=tuple(items))


def _result_from_payload(response_json: Mapping[str, object]) -> ConfigureResult:
    quantities = response_json.get("quantities")
    blockers = response_json.get("blockers")
    if not isinstance(quantities, Mapping) or not isinstance(blockers, list):
        raise RuntimeError("stored production command response is invalid")
    snapshot_id = response_json.get("dimension_evidence_snapshot_id")
    return ConfigureResult(
        config=ConfigView(
            version=_required_int(response_json, "version"),
            selection_status=ProductionSelectionStatus(
                _required_str(response_json, "selection_status")
            ),
            quantities=ImageQuantities(
                main=_required_int(quantities, "main"),
                scene=_required_int(quantities, "scene"),
                benefit=_required_int(quantities, "benefit"),
                dimension=_required_int(quantities, "dimension"),
                usage=_required_int(quantities, "usage"),
                package=_required_int(quantities, "package"),
                comparison=_required_int(quantities, "comparison"),
            ),
            insufficient_reason=_optional_str(response_json, "insufficient_reason"),
            dimension_evidence_snapshot_id=(
                None if snapshot_id is None else UUID(_required_str(response_json, "dimension_evidence_snapshot_id"))
            ),
            dimension_evidence_digest=_optional_str(response_json, "dimension_evidence_digest"),
            requires_revalidation=_required_bool(response_json, "requires_revalidation"),
            blockers=tuple(_required_str_value(value) for value in blockers),
        ),
        quantities_cleared=_required_bool(response_json, "quantities_cleared"),
    )


def _required_int(value: Mapping[str, object], key: str) -> int:
    item = value.get(key)
    if not isinstance(item, int) or isinstance(item, bool):
        raise RuntimeError("stored production command response is invalid")
    return item


def _required_str(value: Mapping[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str):
        raise RuntimeError("stored production command response is invalid")
    return item


def _optional_str(value: Mapping[str, object], key: str) -> str | None:
    item = value.get(key)
    if item is None:
        return None
    if not isinstance(item, str):
        raise RuntimeError("stored production command response is invalid")
    return item


def _required_bool(value: Mapping[str, object], key: str) -> bool:
    item = value.get(key)
    if not isinstance(item, bool):
        raise RuntimeError("stored production command response is invalid")
    return item


def _required_str_value(value: object) -> str:
    if not isinstance(value, str):
        raise RuntimeError("stored production command response is invalid")
    return value


def _is_idempotency_constraint_violation(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    if getattr(diagnostic, "constraint_name", None) == _IDEMPOTENCY_CONSTRAINT:
        return True
    return isinstance(error.orig, sqlite3.IntegrityError) and str(error.orig) == (
        "UNIQUE constraint failed: production_config_commands.organization_id, "
        "production_config_commands.account_id, production_config_commands.idempotency_key"
    )
