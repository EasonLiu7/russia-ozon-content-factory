from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


def _business_space_scope(table_name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["business_space_id", "organization_id"],
        ["business_spaces.id", "business_spaces.organization_id"],
        name=f"fk_{table_name}_business_space_scope",
        ondelete="RESTRICT",
    )


def _organization_scope(table_name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id"],
        ["organizations.id"],
        name=f"fk_{table_name}_organization",
        ondelete="RESTRICT",
    )


class SelectionProject(Base):
    __tablename__ = "selection_projects"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            name="uq_selection_projects_id_scope",
        ),
        CheckConstraint("row_version >= 1", name="ck_selection_projects_row_version"),
        CheckConstraint(
            "status IN ('ACTIVE', 'ARCHIVED')",
            name="ck_selection_projects_status",
        ),
        _organization_scope("selection_projects"),
        _business_space_scope("selection_projects"),
        Index(
            "ix_selection_projects_scope_status",
            "organization_id",
            "business_space_id",
            "status",
            "updated_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    target_market: Mapped[str] = mapped_column(String(80), nullable=False)
    target_platform: Mapped[str] = mapped_column(String(40), nullable=False)
    presets_json: Mapped[list[str]] = mapped_column(JSON_DOCUMENT, default=list, nullable=False)
    conditions_json: Mapped[dict[str, object]] = mapped_column(
        JSON_DOCUMENT, default=dict, nullable=False
    )
    gates_json: Mapped[dict[str, object]] = mapped_column(
        JSON_DOCUMENT, default=dict, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="ACTIVE", server_default=text("'ACTIVE'")
    )
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_by_account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class SelectionRun(Base):
    __tablename__ = "selection_runs"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            name="uq_selection_runs_id_scope",
        ),
        CheckConstraint(
            "project_version >= 1 AND row_version >= 1",
            name="ck_selection_runs_versions",
        ),
        CheckConstraint(
            "status IN ('RUNNING', 'COMPLETED', 'FAILED')",
            name="ck_selection_runs_status",
        ),
        CheckConstraint(
            "total_count >= 0 AND recommended_count >= 0 AND watch_count >= 0 "
            "AND eliminated_count >= 0",
            name="ck_selection_runs_counts",
        ),
        CheckConstraint(
            "total_count = recommended_count + watch_count + eliminated_count",
            name="ck_selection_runs_count_total",
        ),
        _organization_scope("selection_runs"),
        _business_space_scope("selection_runs"),
        ForeignKeyConstraint(
            ["project_id", "organization_id", "business_space_id"],
            [
                "selection_projects.id",
                "selection_projects.organization_id",
                "selection_projects.business_space_id",
            ],
            name="fk_selection_runs_project_scope",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_selection_runs_scope_project_created",
            "organization_id",
            "business_space_id",
            "project_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="RUNNING", server_default=text("'RUNNING'")
    )
    project_snapshot_json: Mapped[dict[str, object]] = mapped_column(
        JSON_DOCUMENT, default=dict, nullable=False
    )
    coverage_json: Mapped[dict[str, object]] = mapped_column(
        JSON_DOCUMENT, default=dict, nullable=False
    )
    total_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recommended_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    watch_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    eliminated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_by_account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CandidateProduct(Base):
    __tablename__ = "candidate_products"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            name="uq_candidate_products_id_scope",
        ),
        UniqueConstraint(
            "organization_id",
            "business_space_id",
            "source_kind",
            "source_product_id",
            name="uq_candidate_products_scope_source",
        ),
        UniqueConstraint(
            "organization_id",
            "business_space_id",
            "claim_idempotency_key",
            name="uq_candidate_products_scope_claim_key",
        ),
        CheckConstraint("row_version >= 1", name="ck_candidate_products_row_version"),
        CheckConstraint(
            "source_kind = '1688_CAPTURE_SNAPSHOT'",
            name="ck_candidate_products_source_kind",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'CLAIMED')", name="ck_candidate_products_status"
        ),
        CheckConstraint(
            "(claim_idempotency_key IS NULL AND claim_request_digest IS NULL) OR "
            "(claim_idempotency_key IS NOT NULL AND claim_request_digest IS NOT NULL)",
            name="ck_candidate_products_claim_idempotency_pair",
        ),
        _organization_scope("candidate_products"),
        _business_space_scope("candidate_products"),
        ForeignKeyConstraint(
            ["source_product_id"],
            ["source_products.id"],
            name="fk_candidate_products_source_product",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["snapshot_id"],
            ["capture_snapshots.id"],
            name="fk_candidate_products_snapshot",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_candidate_products_scope_status",
            "organization_id",
            "business_space_id",
            "status",
            "updated_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    snapshot_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    canonical_key: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="ACTIVE", server_default=text("'ACTIVE'")
    )
    evidence_json: Mapped[dict[str, object]] = mapped_column(
        JSON_DOCUMENT, default=dict, nullable=False
    )
    claimed_master_product_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("master_products.id", ondelete="RESTRICT")
    )
    claim_idempotency_key: Mapped[str | None] = mapped_column(String(128))
    claim_request_digest: Mapped[str | None] = mapped_column(String(64))
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_by_account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class SelectionResult(Base):
    __tablename__ = "selection_results"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "source_product_id",
            "snapshot_id",
            name="uq_selection_results_run_source_snapshot",
        ),
        CheckConstraint("row_version >= 1", name="ck_selection_results_row_version"),
        CheckConstraint(
            "source_kind = '1688_CAPTURE_SNAPSHOT'",
            name="ck_selection_results_source_kind",
        ),
        CheckConstraint(
            "purchase_price IS NULL OR purchase_price >= 0",
            name="ck_selection_results_purchase_price",
        ),
        CheckConstraint("score >= 0 AND score <= 100", name="ck_selection_results_score"),
        CheckConstraint(
            "classification IN ('RECOMMENDED', 'WATCH', 'ELIMINATED')",
            name="ck_selection_results_classification",
        ),
        _organization_scope("selection_results"),
        _business_space_scope("selection_results"),
        ForeignKeyConstraint(
            ["run_id", "organization_id", "business_space_id"],
            [
                "selection_runs.id",
                "selection_runs.organization_id",
                "selection_runs.business_space_id",
            ],
            name="fk_selection_results_run_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["candidate_id", "organization_id", "business_space_id"],
            [
                "candidate_products.id",
                "candidate_products.organization_id",
                "candidate_products.business_space_id",
            ],
            name="fk_selection_results_candidate_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["source_product_id"],
            ["source_products.id"],
            name="fk_selection_results_source_product",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["snapshot_id"],
            ["capture_snapshots.id"],
            name="fk_selection_results_snapshot",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_selection_results_run_classification",
            "run_id",
            "classification",
            "score",
        ),
        Index(
            "ix_selection_results_scope_retention",
            "organization_id",
            "business_space_id",
            "retention_until",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    snapshot_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(1000), nullable=False)
    thumbnail_url: Mapped[str | None] = mapped_column(Text)
    supplier_name: Mapped[str | None] = mapped_column(String(240))
    purchase_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    classification: Mapped[str] = mapped_column(String(24), nullable=False)
    evidence_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, nullable=False)
    retention_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    candidate_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    claimed_master_product_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("master_products.id", ondelete="RESTRICT")
    )
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
