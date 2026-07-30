from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request

from app.celery_app import celery_app
from app.modules.accounts.router import ApiError
from app.modules.image_generation.schemas import (
    CreateImageJobBatchRequest,
    CreateImageJobRequest,
    ImageAssetResponse,
    ImageJobBatchResponse,
    ImageJobResponse,
    ImagePackageResponse,
    ImageProviderStatusResponse,
    ReviewImageAssetRequest,
)
from app.modules.image_generation.service import (
    CreateImageJob,
    ImageGenerationService,
    ImageJobError,
)
from app.modules.tenancy.dependencies import (
    require_tenant_capability,
    require_tenant_context,
)
from app.modules.tenancy.service import TenantContext

image_generation_router = APIRouter()


def get_image_generation_service(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_context)],
) -> ImageGenerationService:
    settings = request.app.state.settings
    return ImageGenerationService(
        request.app.state.container.session_factory,
        organization_id=context.organization_id,
        provider_model=settings.ai_image_model,
        provider_profile=settings.ai_image_provider_profile,
        request_price_cny=settings.ai_image_request_price_cny,
        price_version=settings.ai_image_price_version,
    )


def _raise(error: ImageJobError) -> NoReturn:
    if error.code in {
        "IMAGE_ASSET_NOT_FOUND",
        "IMAGE_CONTENT_PACKAGE_NOT_FOUND",
        "IMAGE_JOB_NOT_FOUND",
        "IMAGE_SKU_NOT_FOUND",
    }:
        raise ApiError(status_code=404, code=error.code, message="图片任务引用不存在") from error
    if error.code in {
        "IMAGE_ASSET_FROZEN",
        "IMAGE_ASSET_NOT_APPROVED",
        "IMAGE_ASSET_QUALITY_BLOCKED",
        "IMAGE_ASSET_VERSION_CONFLICT",
        "IMAGE_JOB_IDEMPOTENCY_REUSED",
        "IMAGE_PACKAGE_IDEMPOTENCY_REUSED",
    }:
        raise ApiError(
            status_code=409, code=error.code, message="幂等键已用于其他图片任务"
        ) from error
    raise ApiError(status_code=422, code=error.code, message="图片任务不符合业务规则") from error


@image_generation_router.get(
    "/image-generation/provider-status",
    response_model=ImageProviderStatusResponse,
)
def provider_status(
    request: Request,
    _context: Annotated[TenantContext, Depends(require_tenant_capability("content:edit"))],
) -> ImageProviderStatusResponse:
    settings = request.app.state.settings
    configured = bool(
        settings.ai_image_base_url
        and settings.ai_image_api_key.get_secret_value()
        and settings.ai_image_model
    )
    return ImageProviderStatusResponse(
        enabled=settings.ai_image_enabled,
        configured=configured,
        model=settings.ai_image_model,
        profile=settings.ai_image_provider_profile,
        external_calls_allowed=settings.ai_image_enabled and configured,
    )


@image_generation_router.post(
    "/products/{product_id}/image-generation-jobs",
    response_model=ImageJobResponse,
    status_code=201,
)
def create_image_job(
    product_id: UUID,
    payload: CreateImageJobRequest,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("content:edit"))],
    service: Annotated[ImageGenerationService, Depends(get_image_generation_service)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
) -> ImageJobResponse:
    try:
        view = service.create_job(
            account_id=context.account_id,
            actor_id=context.account_id,
            product_id=product_id,
            command=CreateImageJob(
                content_package_id=payload.content_package_id,
                sku_id=payload.sku_id,
                image_type=payload.image_type,
                quantity=payload.quantity,
                prompt=payload.prompt,
                size=payload.size,
                quality=payload.quality,
                output_format=payload.output_format,
            ),
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
        )
    except ImageJobError as error:
        _raise(error)
    return ImageJobResponse.from_view(view)


@image_generation_router.get(
    "/products/{product_id}/image-generation-jobs",
    response_model=list[ImageJobResponse],
)
def list_image_jobs(
    product_id: UUID,
    context: Annotated[TenantContext, Depends(require_tenant_capability("content:edit"))],
    service: Annotated[ImageGenerationService, Depends(get_image_generation_service)],
) -> list[ImageJobResponse]:
    return [
        ImageJobResponse.from_view(value)
        for value in service.list_jobs(context.account_id, product_id)
    ]


@image_generation_router.post(
    "/products/{product_id}/image-generation-jobs/batch",
    response_model=ImageJobBatchResponse,
    status_code=201,
)
def create_image_job_batch(
    product_id: UUID,
    payload: CreateImageJobBatchRequest,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("content:edit"))],
    service: Annotated[ImageGenerationService, Depends(get_image_generation_service)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=100)],
) -> ImageJobBatchResponse:
    try:
        view = service.create_batch(
            account_id=context.account_id,
            actor_id=context.account_id,
            product_id=product_id,
            commands=tuple(
                CreateImageJob(
                    content_package_id=item.content_package_id,
                    sku_id=item.sku_id,
                    image_type=item.image_type,
                    quantity=item.quantity,
                    prompt=item.prompt,
                    size=item.size,
                    quality=item.quality,
                    output_format=item.output_format,
                )
                for item in payload.items
            ),
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
        )
    except ImageJobError as error:
        _raise(error)
    return ImageJobBatchResponse.from_view(view)


@image_generation_router.get(
    "/products/{product_id}/image-assets",
    response_model=list[ImageAssetResponse],
)
def list_image_assets(
    product_id: UUID,
    context: Annotated[TenantContext, Depends(require_tenant_capability("content:edit"))],
    service: Annotated[ImageGenerationService, Depends(get_image_generation_service)],
) -> list[ImageAssetResponse]:
    return [
        ImageAssetResponse.from_view(value)
        for value in service.list_assets(account_id=context.account_id, product_id=product_id)
    ]


@image_generation_router.post(
    "/image-assets/{asset_id}/review",
    response_model=ImageAssetResponse,
)
def review_image_asset(
    asset_id: UUID,
    payload: ReviewImageAssetRequest,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("content:approve"))],
    service: Annotated[ImageGenerationService, Depends(get_image_generation_service)],
) -> ImageAssetResponse:
    try:
        value = service.review_asset(
            account_id=context.account_id,
            actor_id=context.account_id,
            asset_id=asset_id,
            decision=payload.decision,
            reason=payload.reason,
            expected_row_version=payload.expected_row_version,
            request_id=request.state.request_id,
        )
    except ImageJobError as error:
        _raise(error)
    return ImageAssetResponse.from_view(value)


@image_generation_router.post(
    "/image-assets/{asset_id}/packages",
    response_model=ImagePackageResponse,
    status_code=201,
)
def freeze_image_asset(
    asset_id: UUID,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("version:freeze"))],
    service: Annotated[ImageGenerationService, Depends(get_image_generation_service)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
) -> ImagePackageResponse:
    try:
        value = service.freeze_asset(
            account_id=context.account_id,
            actor_id=context.account_id,
            asset_id=asset_id,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
        )
    except ImageJobError as error:
        _raise(error)
    return ImagePackageResponse.from_view(value)


@image_generation_router.get(
    "/products/{product_id}/image-packages",
    response_model=list[ImagePackageResponse],
)
def list_image_packages(
    product_id: UUID,
    context: Annotated[TenantContext, Depends(require_tenant_capability("content:edit"))],
    service: Annotated[ImageGenerationService, Depends(get_image_generation_service)],
) -> list[ImagePackageResponse]:
    return [
        ImagePackageResponse.from_view(value)
        for value in service.list_packages(account_id=context.account_id, product_id=product_id)
    ]


@image_generation_router.post(
    "/image-generation-jobs/{job_id}/start",
    status_code=202,
)
def start_image_job(
    job_id: UUID,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("content:edit"))],
) -> dict[str, str]:
    settings = request.app.state.settings
    if not settings.ai_image_enabled:
        raise ApiError(
            status_code=409,
            code="AI_IMAGE_PROVIDER_DISABLED",
            message="AI 图片供应商尚未启用",
        )
    if not settings.ai_image_base_url or not settings.ai_image_api_key.get_secret_value():
        raise ApiError(
            status_code=409,
            code="AI_IMAGE_PROVIDER_NOT_CONFIGURED",
            message="AI 图片供应商尚未完成安全配置",
        )
    try:
        celery_app.send_task(
            "image_generation.run_job",
            args=[
                str(context.organization_id),
                str(context.account_id),
                str(job_id),
            ],
            task_id=f"image-generation:{job_id}",
            queue="ai-images",
        )
    except Exception as error:
        raise ApiError(
            status_code=503,
            code="AI_IMAGE_QUEUE_UNAVAILABLE",
            message="图片任务队列暂时不可用",
        ) from error
    return {"job_id": str(job_id), "status": "QUEUED"}
