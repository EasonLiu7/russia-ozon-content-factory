from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VariantInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku_code: str = Field(min_length=1, max_length=100)
    option_values: dict[str, object] = Field(default_factory=dict)
    barcode: str | None = Field(default=None, max_length=80)


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=300)
    brand: str | None = Field(default=None, max_length=160)
    default_language: str = Field(default="zh-CN", max_length=16)
    variants: list[VariantInput] = Field(min_length=1, max_length=200)


class SelfOwnedProductInput(ProductCreate):
    purchase_price: Decimal = Field(ge=0)
    currency: str = Field(default="CNY", min_length=3, max_length=8)
    supplier_name: str | None = Field(default=None, max_length=240)
    weight_g: Decimal | None = Field(default=None, gt=0)


class SelfOwnedBatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    products: list[SelfOwnedProductInput] = Field(min_length=1, max_length=200)


class Claim1688Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_product_id: UUID
    snapshot_id: UUID
    product_code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=300)
    brand: str | None = Field(default=None, max_length=160)


class Refresh1688Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_id: UUID


class ProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_row_version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=300)
    brand: str | None = Field(default=None, max_length=160)
    status: str | None = Field(default=None, pattern="^(DRAFT|ACTIVE|DISABLED|ARCHIVED)$")


class SourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_type: str = Field(min_length=1, max_length=40)
    external_id: str = Field(min_length=1, max_length=160)
    url: str | None = None
    supplier_name: str | None = Field(default=None, max_length=240)
    is_primary: bool = False
    purchase_price: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="CNY", min_length=3, max_length=8)
    source_snapshot: dict[str, object] = Field(default_factory=dict)
    priority: int = Field(default=100, ge=1, le=9999)


class SourceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_row_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=500)
    url: str | None = None
    supplier_name: str | None = Field(default=None, max_length=240)
    purchase_price: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=8)
    weight_g: Decimal | None = Field(default=None, gt=0)
    dimensions_cm: dict[str, Decimal] | None = None
    images: list[str] | None = Field(default=None, max_length=100)
    specifications: dict[str, object] | None = None
    priority: int | None = Field(default=None, ge=1, le=9999)


class ProductAutomationGenerate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: str = Field(default="OZON", pattern="^OZON$")
    target_locale: str = Field(default="ru-RU", pattern="^ru-RU$")
    target_market: str = Field(default="RU", pattern="^RU$")


class ProductAutomationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_row_version: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=500)
    bullet_points: list[str] = Field(min_length=1, max_length=20)
    description: str = Field(min_length=1, max_length=10000)
    image_urls: list[str] = Field(default_factory=list, max_length=100)


class PlatformMappingUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_id: str = Field(min_length=1, max_length=120)
    type_id: str | None = Field(default=None, max_length=120)
    attributes: dict[str, object] = Field(default_factory=dict)
    packaging: dict[str, object] = Field(default_factory=dict)
    compliance: dict[str, object] = Field(default_factory=dict)
    rule_version: str = Field(default="manual-v1", max_length=40)
    required_attribute_ids: list[str] = Field(default_factory=list, max_length=500)
    validate_with_ozon: bool = False
    store_reference: str | None = Field(default=None, max_length=120)


class PricingQuoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: str = Field(min_length=1, max_length=40)
    currency: str = Field(min_length=3, max_length=8)
    exchange_rate: Decimal = Field(gt=0)
    platform_fee_rate: Decimal = Field(ge=0, lt=1)
    logistics_cost: Decimal = Field(ge=0)
    target_margin_rate: Decimal = Field(ge=0, lt=1)
    sale_price: Decimal | None = Field(default=None, gt=0)
    weight_g: Decimal = Field(gt=0)
    domestic_shipping_cost: Decimal = Field(default=Decimal("0"), ge=0)
    packaging_cost: Decimal = Field(default=Decimal("0"), ge=0)
    other_cost: Decimal = Field(default=Decimal("0"), ge=0)
    minimum_margin_rate: Decimal = Field(default=Decimal("0.10"), ge=0, lt=1)
    minimum_profit_cny: Decimal = Field(default=Decimal("0"), ge=0)
    exchange_fluctuation_rate: Decimal = Field(default=Decimal("0"), ge=0, lt=1)
    label_fee_cny: Decimal = Field(default=Decimal("0"), ge=0)
    price_rounding_step: Decimal = Field(default=Decimal("1"), gt=0)
    logistics_route_id: str | None = Field(default=None, max_length=120)
    pricing_template: str = Field(default="OZON_OPERATION_TOOL_20260731", max_length=80)


class PricingPolicyUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_row_version: int | None = Field(default=None, ge=1)
    name: str = Field(min_length=1, max_length=160)
    exchange_rate: Decimal = Field(gt=0)
    exchange_fluctuation_rate: Decimal = Field(default=Decimal("0"), ge=0, lt=1)
    platform_fee_rate: Decimal = Field(ge=0, lt=1)
    target_margin_rate: Decimal = Field(ge=0, lt=1)
    minimum_margin_rate: Decimal = Field(default=Decimal("0.10"), ge=0, lt=1)
    minimum_profit_cny: Decimal = Field(default=Decimal("0"), ge=0)
    domestic_shipping_cost_cny: Decimal = Field(default=Decimal("0"), ge=0)
    packaging_cost_cny: Decimal = Field(default=Decimal("0"), ge=0)
    label_fee_cny: Decimal = Field(default=Decimal("0"), ge=0)
    other_cost_cny: Decimal = Field(default=Decimal("0"), ge=0)
    price_rounding_step: Decimal = Field(default=Decimal("1"), gt=0)
    currency: str = Field(default="RUB", min_length=3, max_length=8)
    pricing_template: str = Field(default="OZON_OPERATION_TOOL_20260731", max_length=80)


class ShippingRateUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_row_version: int | None = Field(default=None, ge=1)
    route_code: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=160)
    base_cost: Decimal = Field(ge=0)
    per_kg_cost: Decimal = Field(default=Decimal("0"), ge=0)
    minimum_weight_g: Decimal = Field(default=Decimal("0"), ge=0)
    maximum_weight_g: Decimal | None = Field(default=None, gt=0)
    maximum_length_cm: Decimal | None = Field(default=None, gt=0)
    maximum_declared_value_cny: Decimal | None = Field(default=None, gt=0)
    destination: str = Field(default="RU", min_length=2, max_length=80)
    quote_valid_until: datetime | None = None
    enabled: bool = True


class PricingOverrideUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_row_version: int | None = Field(default=None, ge=1)
    target_margin_rate: Decimal | None = Field(default=None, ge=0, lt=1)
    minimum_margin_rate: Decimal | None = Field(default=None, ge=0, lt=1)
    minimum_profit_cny: Decimal | None = Field(default=None, ge=0)
    manual_sale_price: Decimal | None = Field(default=None, gt=0)
    shipping_rate_id: UUID | None = None


class ListingPackageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: str = Field(min_length=1, max_length=40)
    title: str = Field(max_length=500)
    description: str = Field(max_length=10000)
    bullet_points: list[str] = Field(max_length=20)
    image_urls: list[str] = Field(max_length=100)
    content_provider: str = Field(default="AI_ASSISTED", max_length=40)
    content_failure_code: str | None = Field(default=None, max_length=120)
    image_failure_code: str | None = Field(default=None, max_length=120)
    content_package_id: UUID | None = None
    image_package_ids: list[UUID] = Field(default_factory=list, max_length=100)


class ListingPackageReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(APPROVE|REJECT)$")
    reason: str = Field(default="", max_length=2000)


class MerchandisingDryRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_reference: str = Field(min_length=1, max_length=120)


class ProductProductionJobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(
        pattern="^(ASSIGN_OWNER|RECOMMEND_CATEGORY|GENERATE_CONTENT|RUN_PRICING|SUBMIT_REVIEW|RUN_DRY_RUN|AUTOMATE_PRODUCT)$"
    )
    product_ids: list[UUID] = Field(min_length=1, max_length=500)
    parameters: dict[str, object] = Field(default_factory=dict)
