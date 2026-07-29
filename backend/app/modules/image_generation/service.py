from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import json
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.catalog.models import Sku
from app.modules.content.models import ContentPackage
from app.modules.image_generation.models import (
    GeneratedImageAsset,
    ImageAssetPackage,
    ImageAssetReview,
    ImageGenerationJob,
)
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


@dataclass(frozen=True, slots=True)
class ImageJobBatchView:
    jobs: tuple[ImageJobView, ...]
    total_quantity: int
    estimated_cost_microunits: int
    price_currency: str


@dataclass(frozen=True, slots=True)
class ImageAssetView:
    id: UUID
    generation_job_id: UUID
    version: int
    sha256_hex: str
    content_type: str
    byte_size: int
    width_px: int | None
    height_px: int | None
    quality_findings: list[dict[str, str]]
    status: str
    row_version: int


@dataclass(frozen=True, slots=True)
class ImagePackageView:
    id: UUID
    product_id: UUID
    content_package_id: UUID
    image_asset_id: UUID
    image_asset_version: int
    digest: str
    payload: dict[str, object]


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

    def list_jobs(self, account_id: UUID, product_id: UUID) -> tuple[ImageJobView, ...]:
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

    def create_batch(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        product_id: UUID,
        commands: tuple[CreateImageJob, ...],
        idempotency_key: str,
        request_id: str,
    ) -> ImageJobBatchView:
        if not 1 <= len(commands) <= 20:
            raise ImageJobError("IMAGE_BATCH_SIZE_INVALID")
        for command in commands:
            _validate_command(command)
        quote = quote_image_request(
            profile=self._provider_profile,
            request_price_cny=self._request_price_cny,
            quantity=sum(command.quantity for command in commands),
            price_version=self._price_version,
        )
        if quote.total_price_microunits > 20_000_000:
            raise ImageJobError("IMAGE_BATCH_ESTIMATED_COST_EXCEEDED")
        views: list[ImageJobView] = []
        with self._sessions() as session, session.begin():
            for index, command in enumerate(commands, start=1):
                item_key = f"{idempotency_key}:{index:02d}"
                replay = session.scalar(
                    select(ImageGenerationJob).where(
                        ImageGenerationJob.account_id == account_id,
                        ImageGenerationJob.idempotency_key == item_key,
                    )
                )
                if replay is not None:
                    if not _matches(replay, product_id, command):
                        raise ImageJobError("IMAGE_JOB_IDEMPOTENCY_REUSED")
                    views.append(_view(replay))
                    continue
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
                item_quote = quote_image_request(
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
                    estimated_cost_microunits=item_quote.total_price_microunits,
                    price_currency=item_quote.currency,
                    price_version=item_quote.price_version,
                    status="QUEUED",
                    failure_code=None,
                    idempotency_key=item_key,
                    created_by_account_id=actor_id,
                )
                session.add(job)
                session.flush()
                self._audit.append(
                    session,
                    AuditEventDraft(
                        actor_id=actor_id,
                        action="image_generation.batch_job_created",
                        entity_type="image_generation_job",
                        entity_id=str(job.id),
                        request_id=request_id,
                        before=None,
                        after={
                            "status": job.status,
                            "batch_index": index,
                            "estimated_cost_microunits": job.estimated_cost_microunits,
                        },
                        context={
                            "product_id": str(product_id),
                            "batch_idempotency_key": idempotency_key,
                            "external_call": False,
                        },
                    ),
                )
                views.append(_view(job))
        return ImageJobBatchView(
            jobs=tuple(views),
            total_quantity=sum(item.quantity for item in views),
            estimated_cost_microunits=sum(item.estimated_cost_microunits for item in views),
            price_currency="CNY",
        )

    def list_assets(self, *, account_id: UUID, product_id: UUID) -> tuple[ImageAssetView, ...]:
        with self._sessions() as session:
            assets = session.scalars(
                select(GeneratedImageAsset)
                .join(
                    ImageGenerationJob,
                    ImageGenerationJob.id == GeneratedImageAsset.generation_job_id,
                )
                .where(
                    GeneratedImageAsset.account_id == account_id,
                    ImageGenerationJob.source_product_id == product_id,
                )
                .order_by(GeneratedImageAsset.created_at.desc())
            ).all()
            return tuple(_asset_view(asset) for asset in assets)

    def review_asset(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        asset_id: UUID,
        decision: str,
        reason: str,
        expected_row_version: int,
        request_id: str,
    ) -> ImageAssetView:
        if decision not in {"APPROVE", "REJECT"}:
            raise ImageJobError("IMAGE_REVIEW_DECISION_INVALID")
        if not reason.strip() or len(reason.strip()) > 2_000:
            raise ImageJobError("IMAGE_REVIEW_REASON_INVALID")
        with self._sessions() as session, session.begin():
            asset = session.scalar(
                select(GeneratedImageAsset).where(
                    GeneratedImageAsset.account_id == account_id,
                    GeneratedImageAsset.id == asset_id,
                )
            )
            if asset is None:
                raise ImageJobError("IMAGE_ASSET_NOT_FOUND")
            if asset.status == "FROZEN":
                raise ImageJobError("IMAGE_ASSET_FROZEN")
            if asset.row_version != expected_row_version:
                raise ImageJobError("IMAGE_ASSET_VERSION_CONFLICT")
            if decision == "APPROVE" and any(
                item.get("severity") == "BLOCKING" for item in asset.quality_findings_json
            ):
                raise ImageJobError("IMAGE_ASSET_QUALITY_BLOCKED")
            before_version = asset.row_version
            asset.status = "APPROVED" if decision == "APPROVE" else "REJECTED"
            asset.row_version += 1
            session.add(
                ImageAssetReview(
                    organization_id=self._organization_id,
                    account_id=account_id,
                    image_asset_id=asset.id,
                    decision=decision,
                    reason=reason.strip(),
                    findings_snapshot_json=asset.quality_findings_json,
                    before_version=before_version,
                    after_version=asset.row_version,
                    reviewed_by_account_id=actor_id,
                )
            )
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="image_asset.reviewed",
                    entity_type="generated_image_asset",
                    entity_id=str(asset.id),
                    request_id=request_id,
                    before={"status": "GENERATED", "row_version": before_version},
                    after={"status": asset.status, "row_version": asset.row_version},
                    context={"decision": decision},
                ),
            )
            return _asset_view(asset)

    def freeze_asset(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        asset_id: UUID,
        idempotency_key: str,
        request_id: str,
    ) -> ImagePackageView:
        with self._sessions() as session, session.begin():
            replay = session.scalar(
                select(ImageAssetPackage).where(
                    ImageAssetPackage.account_id == account_id,
                    ImageAssetPackage.idempotency_key == idempotency_key,
                )
            )
            if replay is not None:
                if replay.image_asset_id != asset_id:
                    raise ImageJobError("IMAGE_PACKAGE_IDEMPOTENCY_REUSED")
                return _package_view(replay)
            asset = session.scalar(
                select(GeneratedImageAsset).where(
                    GeneratedImageAsset.account_id == account_id,
                    GeneratedImageAsset.id == asset_id,
                )
            )
            if asset is None:
                raise ImageJobError("IMAGE_ASSET_NOT_FOUND")
            if asset.status != "APPROVED":
                raise ImageJobError("IMAGE_ASSET_NOT_APPROVED")
            job = session.scalar(
                select(ImageGenerationJob).where(
                    ImageGenerationJob.account_id == account_id,
                    ImageGenerationJob.id == asset.generation_job_id,
                )
            )
            if job is None:
                raise ImageJobError("IMAGE_JOB_NOT_FOUND")
            payload: dict[str, object] = {
                "image_asset_id": str(asset.id),
                "image_asset_version": asset.version,
                "sha256_hex": asset.sha256_hex,
                "content_type": asset.content_type,
                "byte_size": asset.byte_size,
                "width_px": asset.width_px,
                "height_px": asset.height_px,
                "image_type": job.image_type,
                "sku_id": str(job.sku_id) if job.sku_id else None,
            }
            digest = sha256(
                json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            package = ImageAssetPackage(
                organization_id=self._organization_id,
                account_id=account_id,
                source_product_id=job.source_product_id,
                content_package_id=job.content_package_id,
                image_asset_id=asset.id,
                image_asset_version=asset.version,
                digest=digest,
                payload_json=payload,
                idempotency_key=idempotency_key,
                frozen_by_account_id=actor_id,
            )
            session.add(package)
            asset.status = "FROZEN"
            asset.row_version += 1
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="image_asset.package_frozen",
                    entity_type="image_asset_package",
                    entity_id=str(package.id),
                    request_id=request_id,
                    before=None,
                    after={"digest": digest, "image_asset_id": str(asset.id)},
                    context={"external_write": False},
                ),
            )
            return _package_view(package)

    def list_packages(self, *, account_id: UUID, product_id: UUID) -> tuple[ImagePackageView, ...]:
        with self._sessions() as session:
            packages = session.scalars(
                select(ImageAssetPackage)
                .where(
                    ImageAssetPackage.account_id == account_id,
                    ImageAssetPackage.source_product_id == product_id,
                )
                .order_by(ImageAssetPackage.created_at.desc())
            ).all()
            return tuple(_package_view(package) for package in packages)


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


def _asset_view(asset: GeneratedImageAsset) -> ImageAssetView:
    return ImageAssetView(
        id=asset.id,
        generation_job_id=asset.generation_job_id,
        version=asset.version,
        sha256_hex=asset.sha256_hex,
        content_type=asset.content_type,
        byte_size=asset.byte_size,
        width_px=asset.width_px,
        height_px=asset.height_px,
        quality_findings=asset.quality_findings_json,
        status=asset.status,
        row_version=asset.row_version,
    )


def _package_view(package: ImageAssetPackage) -> ImagePackageView:
    return ImagePackageView(
        id=package.id,
        product_id=package.source_product_id,
        content_package_id=package.content_package_id,
        image_asset_id=package.image_asset_id,
        image_asset_version=package.image_asset_version,
        digest=package.digest,
        payload=package.payload_json,
    )


def _matches(job: ImageGenerationJob, product_id: UUID, command: CreateImageJob) -> bool:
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
