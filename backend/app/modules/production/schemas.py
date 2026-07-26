from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.production.enums import ProductionSelectionStatus
from app.modules.production.rules import ImageQuantities
from app.modules.production.service import ConfigView, ConfigureResult, ProductSkuListView, ProductSkuView


class ImageQuantitiesPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    main: int = Field(ge=0, le=10)
    scene: int = Field(ge=0, le=10)
    benefit: int = Field(ge=0, le=10)
    dimension: int = Field(ge=0, le=10)
    usage: int = Field(ge=0, le=10)
    package: int = Field(ge=0, le=10)
    comparison: int = Field(ge=0, le=10)

    def to_domain(self) -> ImageQuantities:
        return ImageQuantities(**self.model_dump())


class ConfigureProductionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=0)
    selection_status: ProductionSelectionStatus
    quantities: ImageQuantitiesPayload
    insufficient_reason: str | None = Field(default=None, max_length=500)


class SkuAttributeResponse(BaseModel):
    name_zh: str
    value_zh: str


class ProductionConfigResponse(BaseModel):
    version: int
    selection_status: ProductionSelectionStatus
    quantities: ImageQuantitiesPayload
    requires_revalidation: bool
    blockers: list[str]
    dimension_evidence_status: Literal["CURRENT", "NOT_REQUIRED", "REVALIDATION_REQUIRED"]
    quantities_cleared: bool

    @classmethod
    def from_result(cls, result: ConfigureResult) -> ProductionConfigResponse:
        fields = _config_response_fields(result.config)
        return cls(
            version=fields.version,
            selection_status=fields.selection_status,
            quantities=fields.quantities,
            requires_revalidation=fields.requires_revalidation,
            blockers=fields.blockers,
            dimension_evidence_status=fields.dimension_evidence_status,
            quantities_cleared=result.quantities_cleared,
        )


class ProductSkuResponse(BaseModel):
    sku_id: UUID
    supplier_sku_id: str | None
    supplier_sku_name_zh: str | None
    attributes: list[SkuAttributeResponse]
    lifecycle_status: str
    identity_needs_review: bool
    has_confirmed_snapshot: bool
    version: int
    selection_status: ProductionSelectionStatus
    quantities: ImageQuantitiesPayload
    requires_revalidation: bool
    blockers: list[str]
    dimension_evidence_status: Literal["CURRENT", "NOT_REQUIRED", "REVALIDATION_REQUIRED"]


class ProductSkuListResponse(BaseModel):
    product_id: UUID
    skus: list[ProductSkuResponse]

    @classmethod
    def from_view(cls, view: ProductSkuListView) -> ProductSkuListResponse:
        return cls(
            product_id=view.source_product_id,
            skus=[_product_sku_response(sku) for sku in view.skus],
        )


@dataclass(frozen=True, slots=True)
class _ConfigResponseFields:
    version: int
    selection_status: ProductionSelectionStatus
    quantities: ImageQuantitiesPayload
    requires_revalidation: bool
    blockers: list[str]
    dimension_evidence_status: Literal["CURRENT", "NOT_REQUIRED", "REVALIDATION_REQUIRED"]


def _product_sku_response(sku: ProductSkuView) -> ProductSkuResponse:
    fields = _config_response_fields(sku.config)
    return ProductSkuResponse(
        sku_id=sku.sku_id,
        supplier_sku_id=sku.supplier_sku_id,
        supplier_sku_name_zh=sku.supplier_sku_name_zh,
        attributes=[SkuAttributeResponse(**attribute) for attribute in sku.attributes],
        lifecycle_status=sku.lifecycle_status,
        identity_needs_review=sku.identity_needs_review,
        has_confirmed_snapshot=sku.has_confirmed_snapshot,
        version=fields.version,
        selection_status=fields.selection_status,
        quantities=fields.quantities,
        requires_revalidation=fields.requires_revalidation,
        blockers=fields.blockers,
        dimension_evidence_status=fields.dimension_evidence_status,
    )


def _config_response_fields(config: ConfigView) -> _ConfigResponseFields:
    if config.requires_revalidation:
        evidence_status: Literal["CURRENT", "NOT_REQUIRED", "REVALIDATION_REQUIRED"] = (
            "REVALIDATION_REQUIRED"
        )
    elif config.quantities.dimension > 0:
        evidence_status = "CURRENT"
    else:
        evidence_status = "NOT_REQUIRED"
    return _ConfigResponseFields(
        version=config.version,
        selection_status=config.selection_status,
        quantities=ImageQuantitiesPayload(
            main=config.quantities.main,
            scene=config.quantities.scene,
            benefit=config.quantities.benefit,
            dimension=config.quantities.dimension,
            usage=config.quantities.usage,
            package=config.quantities.package,
            comparison=config.quantities.comparison,
        ),
        requires_revalidation=config.requires_revalidation,
        blockers=list(config.blockers),
        dimension_evidence_status=evidence_status,
    )
