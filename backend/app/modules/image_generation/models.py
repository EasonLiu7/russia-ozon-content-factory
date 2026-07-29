from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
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

_JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


class ImageGenerationJob(Base):
    __tablename__ = "image_generation_jobs"
    __table_args__ = (
        UniqueConstraint("account_id", "id", name="uq_image_generation_jobs_account_id"),
        UniqueConstraint(
            "account_id",
            "idempotency_key",
            name="uq_image_generation_jobs_account_idempotency",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_image_jobs_account_product",
        ),
        ForeignKeyConstraint(
            ["account_id", "content_package_id"],
            ["content_packages.account_id", "content_packages.id"],
            name="fk_image_jobs_account_content_package",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_image_jobs_account_product_sku",
        ),
        CheckConstraint(
            "status IN ('QUEUED', 'PROCESSING', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="ck_image_generation_jobs_status",
        ),
        CheckConstraint(
            "image_type IN ('MAIN', 'DETAIL', 'LIFESTYLE', 'SELLING_POINT', 'SIZE', 'SKU')",
            name="ck_image_generation_jobs_type",
        ),
        CheckConstraint(
            "quantity >= 1 AND quantity <= 20", name="ck_image_generation_jobs_quantity"
        ),
        CheckConstraint("estimated_cost_microunits > 0", name="ck_image_generation_jobs_cost"),
        Index(
            "ix_image_generation_jobs_product_created",
            "account_id",
            "source_product_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id"),
        nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    content_package_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sku_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    image_type: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(80), nullable=False)
    provider_profile: Mapped[str] = mapped_column(String(80), nullable=False)
    provider_model: Mapped[str] = mapped_column(String(120), nullable=False)
    size: Mapped[str] = mapped_column(String(32), nullable=False)
    quality: Mapped[str] = mapped_column(String(24), nullable=False)
    output_format: Mapped[str] = mapped_column(String(16), nullable=False)
    estimated_cost_microunits: Mapped[int] = mapped_column(BigInteger, nullable=False)
    price_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    price_version: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="QUEUED")
    failure_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class GeneratedImageAsset(Base):
    __tablename__ = "generated_image_assets"
    __table_args__ = (
        UniqueConstraint("account_id", "id", name="uq_generated_image_assets_account_id"),
        UniqueConstraint(
            "account_id",
            "generation_job_id",
            "version",
            name="uq_generated_image_assets_job_version",
        ),
        ForeignKeyConstraint(
            ["account_id", "generation_job_id"],
            ["image_generation_jobs.account_id", "image_generation_jobs.id"],
            name="fk_generated_assets_account_job",
        ),
        CheckConstraint("version >= 1", name="ck_generated_image_assets_version"),
        CheckConstraint("byte_size > 0", name="ck_generated_image_assets_byte_size"),
        CheckConstraint(
            "status IN ('GENERATED', 'APPROVED', 'REJECTED', 'FROZEN')",
            name="ck_generated_image_assets_status",
        ),
        CheckConstraint("row_version >= 1", name="ck_generated_image_assets_row_version"),
        Index("ix_generated_image_assets_job_created", "generation_job_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    generation_job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    content_type: Mapped[str] = mapped_column(String(32), nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    width_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider_response_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    quality_findings_json: Mapped[list[dict[str, str]]] = mapped_column(
        _JSON_DOCUMENT, nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="GENERATED")
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ImageAssetReview(Base):
    __tablename__ = "image_asset_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "image_asset_id"],
            ["generated_image_assets.account_id", "generated_image_assets.id"],
            name="fk_image_reviews_account_asset",
        ),
        CheckConstraint("decision IN ('APPROVE', 'REJECT')", name="ck_image_reviews_decision"),
        Index("ix_image_asset_reviews_asset_created", "image_asset_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    image_asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    findings_snapshot_json: Mapped[list[dict[str, str]]] = mapped_column(
        _JSON_DOCUMENT, nullable=False
    )
    before_version: Mapped[int] = mapped_column(Integer, nullable=False)
    after_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reviewed_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ImageAssetPackage(Base):
    __tablename__ = "image_asset_packages"
    __table_args__ = (
        UniqueConstraint("account_id", "id", name="uq_image_asset_packages_account_id"),
        UniqueConstraint(
            "account_id", "image_asset_id", name="uq_image_asset_packages_account_asset"
        ),
        UniqueConstraint(
            "account_id", "idempotency_key", name="uq_image_asset_packages_account_idempotency"
        ),
        CheckConstraint("image_asset_version >= 1", name="ck_image_asset_packages_version"),
        ForeignKeyConstraint(
            ["account_id", "content_package_id"],
            ["content_packages.account_id", "content_packages.id"],
            name="fk_image_packages_account_content_package",
        ),
        ForeignKeyConstraint(
            ["account_id", "image_asset_id"],
            ["generated_image_assets.account_id", "generated_image_assets.id"],
            name="fk_image_packages_account_asset",
        ),
        Index(
            "ix_image_asset_packages_product_created",
            "account_id",
            "source_product_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    content_package_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    image_asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    image_asset_version: Mapped[int] = mapped_column(Integer, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    frozen_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


def _reject_frozen_package_mutation(_mapper: object, _connection: object, _target: object) -> None:
    raise RuntimeError("frozen image packages are immutable")


event.listen(ImageAssetPackage, "before_update", _reject_frozen_package_mutation)
event.listen(ImageAssetPackage, "before_delete", _reject_frozen_package_mutation)
