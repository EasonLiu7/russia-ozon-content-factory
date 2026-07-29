from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.image_generation.service import ImageJobView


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
