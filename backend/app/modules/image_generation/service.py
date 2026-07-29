from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.catalog.models import Sku
from app.modules.content.models import ContentPackage
from app.modules.image_generation.models import ImageGenerationJob
from app.modules.image_generation.pricing import quote_image_request
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


class ImageJobError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class CreateImageJob:
    content_package_id: UUID
    sku_id: UUID | None
    image_type: str
    quantity: int
    prompt: str
    size: str
    quality: str
    output_format: str


@dataclass(frozen=True, slots=True)
class ImageJobView:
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


class ImageGenerationService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        organization_id: UUID = INTERNAL_ORGANIZATION_ID,
        provider_model: str,
        provider_profile: str,
        request_price_cny: Decimal,
        price_version: str,
        audit_service: AuditService | None = None,
    ) -> None:
        self._sessions = session_factory
        self._organization_id = organization_id
        self._provider_model = provider_model
        self._provider_profile = provider_profile
        self._request_price_cny = request_price_cny
        self._price_version = price_version
        self._audit = audit_service or AuditService()

    def create_job(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        product_id: UUID,
        command: CreateImageJob,
        idempotency_key: str,
        request_id: str,
    ) -> ImageJobView:
        _validate_command(command)
        with self._sessions() as session, session.begin():
            replay = session.scalar(
                select(ImageGenerationJob).where(
                    ImageGenerationJob.account_id == account_id,
                    ImageGenerationJob.idempotency_key == idempotency_key,
                )
            )
            if replay is not None:
                if not _matches(replay, product_id, command):
                    raise ImageJobError("IMAGE_JOB_IDEMPOTENCY_REUSED")
                return _view(replay)
            package = session.scalar(
                select(ContentPackage).where(
                    ContentPackage.account_id == account_id,
                    ContentPackage.id == command.content_package_id,
                    ContentPackage.source_product_id == product_id,
                )
            )
            if package is None:
                raise ImageJobError("IMAGE_CONTENT_PACKAGE_NOT_FOUND")
            if command.sku_id is not None:
                sku = session.scalar(
                    select(Sku).where(
                        Sku.account_id == account_id,
                        Sku.source_product_id == product_id,
                        Sku.id == command.sku_id,
                    )
                )
                if sku is None:
                    raise ImageJobError("IMAGE_SKU_NOT_FOUND")
            quote = quote_image_request(
                profile=self._provider_profile,
                request_price_cny=self._request_price_cny,
                quantity=command.quantity,
                price_version=self._price_version,
            )
            job = ImageGenerationJob(
                organization_id=self._organization_id,
                account_id=account_id,
                source_product_id=product_id,
                content_package_id=package.id,
                sku_id=command.sku_id,
                image_type=command.image_type,
                quantity=command.quantity,
                prompt=command.prompt.strip(),
                prompt_version="image-gpt2-v1",
                provider_profile=self._provider_profile,
                provider_model=self._provider_model,
                size=command.size,
                quality=command.quality,
                output_format=command.output_format,
                estimated_cost_microunits=quote.total_price_microunits,
                price_currency=quote.currency,
                price_version=quote.price_version,
                status="QUEUED",
                failure_code=None,
                idempotency_key=idempotency_key,
                created_by_account_id=actor_id,
            )
            session.add(job)
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="image_generation.job_created",
                    entity_type="image_generation_job",
                    entity_id=str(job.id),
                    request_id=request_id,
                    before=None,
                    after={
                        "status": job.status,
                        "quantity": job.quantity,
                        "estimated_cost_microunits": job.estimated_cost_microunits,
                        "price_currency": job.price_currency,
                    },
                    context={
                        "product_id": str(product_id),
                        "content_package_id": str(package.id),
                        "provider_profile": self._provider_profile,
                        "provider_model": self._provider_model,
                        "external_call": False,
                    },
                ),
            )
            return _view(job)

    def list_jobs(
        self, account_id: UUID, product_id: UUID
    ) -> tuple[ImageJobView, ...]:
        with self._sessions() as session:
            jobs = session.scalars(
                select(ImageGenerationJob)
                .where(
                    ImageGenerationJob.account_id == account_id,
                    ImageGenerationJob.source_product_id == product_id,
                )
                .order_by(ImageGenerationJob.created_at.desc())
            ).all()
            return tuple(_view(job) for job in jobs)


def _validate_command(command: CreateImageJob) -> None:
    if command.image_type not in {
        "MAIN",
        "DETAIL",
        "LIFESTYLE",
        "SELLING_POINT",
        "SIZE",
        "SKU",
    }:
        raise ImageJobError("IMAGE_TYPE_INVALID")
    if not 1 <= command.quantity <= 20:
        raise ImageJobError("IMAGE_QUANTITY_INVALID")
    if not command.prompt.strip() or len(command.prompt.strip()) > 8_000:
        raise ImageJobError("IMAGE_PROMPT_INVALID")
    if command.size not in {"1024x1024", "1536x1024", "1024x1536", "2048x2048"}:
        raise ImageJobError("IMAGE_SIZE_INVALID")
    if command.quality not in {"low", "medium", "high"}:
        raise ImageJobError("IMAGE_QUALITY_INVALID")
    if command.output_format != "png":
        raise ImageJobError("IMAGE_OUTPUT_FORMAT_INVALID")
    if command.image_type == "SKU" and command.sku_id is None:
        raise ImageJobError("IMAGE_SKU_REQUIRED")


def _matches(
    job: ImageGenerationJob, product_id: UUID, command: CreateImageJob
) -> bool:
    return (
        job.source_product_id,
        job.content_package_id,
        job.sku_id,
        job.image_type,
        job.quantity,
        job.prompt,
        job.size,
        job.quality,
        job.output_format,
    ) == (
        product_id,
        command.content_package_id,
        command.sku_id,
        command.image_type,
        command.quantity,
        command.prompt.strip(),
        command.size,
        command.quality,
        command.output_format,
    )


def _view(job: ImageGenerationJob) -> ImageJobView:
    return ImageJobView(
        id=job.id,
        product_id=job.source_product_id,
        content_package_id=job.content_package_id,
        sku_id=job.sku_id,
        image_type=job.image_type,
        quantity=job.quantity,
        prompt=job.prompt,
        provider_profile=job.provider_profile,
        provider_model=job.provider_model,
        size=job.size,
        quality=job.quality,
        output_format=job.output_format,
        estimated_cost_microunits=job.estimated_cost_microunits,
        price_currency=job.price_currency,
        price_version=job.price_version,
        status=job.status,
        failure_code=job.failure_code,
    )
