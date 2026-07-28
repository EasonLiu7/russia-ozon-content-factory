from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    Uuid,
    event,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID
from app.modules.audit.service import SENSITIVE_KEYS, _normalized_key
from app.modules.production.enums import ProductionSelectionStatus


_JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
_MAX_JSON_DEPTH = 8
_MAX_JSON_ITEMS = 100
_MAX_RESPONSE_JSON_BYTES = 131_072
_DIMENSION_EVIDENCE_DIGEST_CHECK = (
    "dimension_evidence_digest IS NULL OR "
    "(length(dimension_evidence_digest) = 64 AND "
    "lower(dimension_evidence_digest) = dimension_evidence_digest AND "
    "replace(replace(replace(replace(replace(replace(replace(replace("
    "replace(replace(replace(replace(replace(replace(replace(replace("
    "dimension_evidence_digest, '0', ''), '1', ''), '2', ''), '3', ''), "
    "'4', ''), '5', ''), '6', ''), '7', ''), '8', ''), '9', ''), "
    "'a', ''), 'b', ''), 'c', ''), 'd', ''), 'e', ''), 'f', '') = '')"
)


def _canonical_response_json(value: object) -> dict[str, object]:
    sanitized = _sanitize_response_json(value)
    if not isinstance(sanitized, dict):
        raise TypeError("production command response must be an object")
    encoded = json.dumps(
        sanitized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    if len(encoded) > _MAX_RESPONSE_JSON_BYTES:
        raise ValueError("production command response exceeds maximum byte size")
    return sanitized


def _sanitize_response_json(value: object, *, depth: int = 0) -> object:
    if depth > _MAX_JSON_DEPTH:
        raise ValueError("production command response exceeds maximum depth")
    if isinstance(value, Mapping):
        if len(value) > _MAX_JSON_ITEMS:
            raise ValueError("production command response exceeds maximum field count")
        result: dict[str, object] = {}
        for key, item in value.items():
            normalized = _normalized_key(key) if isinstance(key, str) else ""
            if not isinstance(key, str) or any(marker in normalized for marker in SENSITIVE_KEYS):
                raise ValueError("production command response contains sensitive field")
            result[key] = _sanitize_response_json(item, depth=depth + 1)
        return result
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        if len(value) > _MAX_JSON_ITEMS:
            raise ValueError("production command response exceeds maximum item count")
        return [_sanitize_response_json(item, depth=depth + 1) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError("production command response contains unsupported JSON value")


class SkuProductionConfig(Base):
    __tablename__ = "sku_production_configs"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        CheckConstraint(
            "selection_status IN ('PENDING', 'SELECTED', 'NOT_SELECTED', 'INSUFFICIENT_DATA')",
            name="ck_sku_production_configs_selection_status",
        ),
        CheckConstraint("main_count BETWEEN 0 AND 10", name="ck_sku_production_configs_main_count"),
        CheckConstraint("scene_count BETWEEN 0 AND 10", name="ck_sku_production_configs_scene_count"),
        CheckConstraint("benefit_count BETWEEN 0 AND 10", name="ck_sku_production_configs_benefit_count"),
        CheckConstraint("dimension_count BETWEEN 0 AND 10", name="ck_sku_production_configs_dimension_count"),
        CheckConstraint("usage_count BETWEEN 0 AND 10", name="ck_sku_production_configs_usage_count"),
        CheckConstraint("package_count BETWEEN 0 AND 10", name="ck_sku_production_configs_package_count"),
        CheckConstraint("comparison_count BETWEEN 0 AND 10", name="ck_sku_production_configs_comparison_count"),
        CheckConstraint(
            "(selection_status = 'SELECTED' AND "
            "main_count + scene_count + benefit_count + dimension_count + usage_count + "
            "package_count + comparison_count BETWEEN 1 AND 30) OR "
            "(selection_status <> 'SELECTED' AND "
            "main_count + scene_count + benefit_count + dimension_count + usage_count + "
            "package_count + comparison_count = 0)",
            name="ck_sku_production_configs_selection_quantities",
        ),
        CheckConstraint(
            "(selection_status = 'INSUFFICIENT_DATA' AND insufficient_reason IS NOT NULL "
            "AND length(trim(insufficient_reason)) BETWEEN 1 AND 500) OR "
            "(selection_status <> 'INSUFFICIENT_DATA' AND insufficient_reason IS NULL)",
            name="ck_sku_production_configs_insufficient_reason",
        ),
        CheckConstraint(
            "(dimension_count = 0 AND dimension_evidence_snapshot_id IS NULL "
            "AND dimension_evidence_digest IS NULL) OR "
            "(dimension_count > 0 AND dimension_evidence_snapshot_id IS NOT NULL "
            "AND dimension_evidence_digest IS NOT NULL)",
            name="ck_sku_production_configs_dimension_evidence",
        ),
        CheckConstraint(
            _DIMENSION_EVIDENCE_DIGEST_CHECK,
            name="ck_sku_production_configs_dimension_evidence_digest",
        ),
        CheckConstraint("row_version >= 1", name="ck_sku_production_configs_row_version"),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_sku_production_configs_account_source_sku",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "dimension_evidence_snapshot_id"],
            [
                "capture_snapshots.account_id",
                "capture_snapshots.source_product_id",
                "capture_snapshots.id",
            ],
            name="fk_sku_production_configs_account_source_dimension_snapshot",
            ondelete="RESTRICT",
        ),
        Index("ix_sku_production_configs_account_source", "account_id", "source_product_id"),
    )

    sku_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    selection_status: Mapped[ProductionSelectionStatus] = mapped_column(
        String(32), nullable=False, default=ProductionSelectionStatus.PENDING.value
    )
    main_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    scene_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    benefit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    dimension_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    usage_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    package_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    comparison_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    insufficient_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    dimension_evidence_snapshot_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    dimension_evidence_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ProductionConfigCommand(Base):
    __tablename__ = "production_config_commands"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "account_id",
            "idempotency_key",
            name="uq_production_config_commands_org_account_key",
        ),
        ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name="fk_production_config_commands_account", ondelete="RESTRICT"
        ),
        Index("ix_production_config_commands_account_created_at", "account_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    response_json: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


@event.listens_for(ProductionConfigCommand, "before_insert")
@event.listens_for(ProductionConfigCommand, "before_update")
def _validate_production_config_command(_mapper: object, _connection: object, target: ProductionConfigCommand) -> None:
    if _SHA256_HEX.fullmatch(target.request_digest) is None:
        raise ValueError("production command request_digest must be a lowercase SHA-256 hex digest")
    target.response_json = _canonical_response_json(target.response_json)
