from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.image_generation.service import (
    ImageAssetView,
    ImageJobBatchView,
    ImageJobView,
    ImagePackageView,
)


class CreateImageJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_package_id: UUID
    sku_id: UUID | None = None
    image_type: str
    quantity: int = Field(ge=1, le=20)
    prompt: str = Field(min_length=1, max_length=8_000)
    size: str
    quality: str
    output_format: str


class ImageJobResponse(BaseModel):
    id: UUID
    product_id: UUID
    content_package_id: UUID
    sku_id: UUID | None
    image_type: str
    quantity: int
    prompt: str
    provider_profile: str
    provider_model: str
    size: str
    quality: str
    output_format: str
    estimated_cost_microunits: int
    price_currency: str
    price_version: str
    status: str
    failure_code: str | None
    external_call_started: bool

    @classmethod
    def from_view(cls, value: ImageJobView) -> "ImageJobResponse":
        return cls(
            id=value.id,
            product_id=value.product_id,
            content_package_id=value.content_package_id,
            sku_id=value.sku_id,
            image_type=value.image_type,
            quantity=value.quantity,
            prompt=value.prompt,
            provider_profile=value.provider_profile,
            provider_model=value.provider_model,
            size=value.size,
            quality=value.quality,
            output_format=value.output_format,
            estimated_cost_microunits=value.estimated_cost_microunits,
            price_currency=value.price_currency,
            price_version=value.price_version,
            status=value.status,
            failure_code=value.failure_code,
            external_call_started=value.status in {"PROCESSING", "SUCCEEDED", "FAILED"},
        )


class ImageProviderStatusResponse(BaseModel):
    enabled: bool
    configured: bool
    model: str
    profile: str
    external_calls_allowed: bool


class CreateImageJobBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[CreateImageJobRequest] = Field(min_length=1, max_length=20)


class ImageJobBatchResponse(BaseModel):
    jobs: list[ImageJobResponse]
    job_count: int
    total_quantity: int
    estimated_cost_microunits: int
    price_currency: str
    external_calls_started: bool

    @classmethod
    def from_view(cls, value: ImageJobBatchView) -> "ImageJobBatchResponse":
        return cls(
            jobs=[ImageJobResponse.from_view(item) for item in value.jobs],
            job_count=len(value.jobs),
            total_quantity=value.total_quantity,
            estimated_cost_microunits=value.estimated_cost_microunits,
            price_currency=value.price_currency,
            external_calls_started=False,
        )


class ReviewImageAssetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: str
    reason: str = Field(min_length=1, max_length=2_000)
    expected_row_version: int = Field(ge=1)


class ImageAssetResponse(BaseModel):
    id: UUID
    generation_job_id: UUID
    version: int
    sha256_hex: str
    content_type: str
    byte_size: int
    width_px: int | None
    height_px: int | None
    quality_findings: list[dict[str, str]]
    quality_passed: bool
    status: str
    row_version: int

    @classmethod
    def from_view(cls, value: ImageAssetView) -> "ImageAssetResponse":
        return cls(
            id=value.id,
            generation_job_id=value.generation_job_id,
            version=value.version,
            sha256_hex=value.sha256_hex,
            content_type=value.content_type,
            byte_size=value.byte_size,
            width_px=value.width_px,
            height_px=value.height_px,
            quality_findings=value.quality_findings,
            quality_passed=not any(
                finding.get("severity") == "BLOCKING" for finding in value.quality_findings
            ),
            status=value.status,
            row_version=value.row_version,
        )


class ImagePackageResponse(BaseModel):
    id: UUID
    product_id: UUID
    content_package_id: UUID
    image_asset_id: UUID
    image_asset_version: int
    digest: str
    payload: dict[str, object]
    external_write: bool = False

    @classmethod
    def from_view(cls, value: ImagePackageView) -> "ImagePackageResponse":
        return cls(
            id=value.id,
            product_id=value.product_id,
            content_package_id=value.content_package_id,
            image_asset_id=value.image_asset_id,
            image_asset_version=value.image_asset_version,
            digest=value.digest,
            payload=value.payload,
        )
