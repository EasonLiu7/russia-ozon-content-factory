from decimal import Decimal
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


class PlatformMappingUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_id: str = Field(min_length=1, max_length=120)
    type_id: str | None = Field(default=None, max_length=120)
    attributes: dict[str, object] = Field(default_factory=dict)
    packaging: dict[str, object] = Field(default_factory=dict)
    compliance: dict[str, object] = Field(default_factory=dict)
    rule_version: str = Field(default="manual-v1", max_length=40)


class PricingQuoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: str = Field(min_length=1, max_length=40)
    currency: str = Field(min_length=3, max_length=8)
    exchange_rate: Decimal = Field(gt=0)
    platform_fee_rate: Decimal = Field(ge=0, lt=1)
    logistics_cost: Decimal = Field(ge=0)
    target_margin_rate: Decimal = Field(ge=0, lt=1)


class ListingPackageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: str = Field(min_length=1, max_length=40)
    title: str = Field(max_length=500)
    description: str = Field(max_length=10000)
    bullet_points: list[str] = Field(max_length=20)
    image_urls: list[str] = Field(max_length=100)
