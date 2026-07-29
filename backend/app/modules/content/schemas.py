from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.content.service import ContentDraftView


class GenerateDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fact_package_id: UUID


class ContentDraftResponse(BaseModel):
    id: UUID
    product_id: UUID
    fact_package_id: UUID
    fact_package_version: int
    version: int
    language: str
    provider_mode: str
    prompt_version: str
    title: str
    bullets: list[str]
    description: str
    specifications: dict[str, str]
    blockers: list[str]
    status: str
    row_version: int

    @classmethod
    def from_view(cls, value: ContentDraftView) -> "ContentDraftResponse":
        return cls(
            id=value.id,
            product_id=value.product_id,
            fact_package_id=value.fact_package_id,
            fact_package_version=value.fact_package_version,
            version=value.version,
            language=value.language,
            provider_mode=value.provider_mode,
            prompt_version=value.prompt_version,
            title=value.title,
            bullets=list(value.bullets),
            description=value.description,
            specifications=value.specifications,
            blockers=list(value.blockers),
            status=value.status,
            row_version=value.row_version,
        )
