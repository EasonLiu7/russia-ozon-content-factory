from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request

from app.modules.accounts.router import ApiError
from app.modules.image_generation.schemas import (
    CreateImageJobRequest,
    ImageJobResponse,
    ImageProviderStatusResponse,
)
from app.modules.image_generation.service import (
    CreateImageJob,
    ImageGenerationService,
    ImageJobError,
)
from app.modules.image_generation.tasks import run_image_generation_job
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
        "IMAGE_CONTENT_PACKAGE_NOT_FOUND",
        "IMAGE_SKU_NOT_FOUND",
    }:
        raise ApiError(status_code=404, code=error.code, message="图片任务引用不存在") from error
    if error.code == "IMAGE_JOB_IDEMPOTENCY_REUSED":
        raise ApiError(status_code=409, code=error.code, message="幂等键已用于其他图片任务") from error
    raise ApiError(status_code=422, code=error.code, message="图片任务不符合业务规则") from error


@image_generation_router.get(
    "/image-generation/provider-status",
    response_model=ImageProviderStatusResponse,
)
def provider_status(
    request: Request,
    _context: Annotated[
        TenantContext, Depends(require_tenant_capability("content:edit"))
    ],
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
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("content:edit"))
    ],
    service: Annotated[ImageGenerationService, Depends(get_image_generation_service)],
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ],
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
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("content:edit"))
    ],
    service: Annotated[ImageGenerationService, Depends(get_image_generation_service)],
) -> list[ImageJobResponse]:
    return [
        ImageJobResponse.from_view(value)
        for value in service.list_jobs(context.account_id, product_id)
    ]


@image_generation_router.post(
    "/image-generation-jobs/{job_id}/start",
    status_code=202,
)
def start_image_job(
    job_id: UUID,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("content:edit"))
    ],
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
        run_image_generation_job.apply_async(
            args=(
                str(context.organization_id),
                str(context.account_id),
                str(job_id),
            ),
            task_id=f"image-generation:{job_id}",
        )
    except Exception as error:
        raise ApiError(
            status_code=503,
            code="AI_IMAGE_QUEUE_UNAVAILABLE",
            message="图片任务队列暂时不可用",
        ) from error
    return {"job_id": str(job_id), "status": "QUEUED"}
