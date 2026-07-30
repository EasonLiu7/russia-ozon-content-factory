from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field

from app.modules.accounts.router import ApiError
from app.modules.publication.service import (
    CreateDryRun,
    DryRunView,
    PublicationError,
    PublicationService,
)
from app.modules.publication.ozon_provider import (
    OzonReadError,
    OzonReadOnlyClient,
)
from app.modules.tenancy.dependencies import require_tenant_capability, require_tenant_context
from app.modules.tenancy.service import TenantContext

publication_router = APIRouter()


class CreateDryRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_package_id: UUID
    image_package_ids: list[UUID] = Field(max_length=100)
    platform: str = "OZON"
    store_reference: str = Field(min_length=1, max_length=120)
    category_id: str = Field(min_length=1, max_length=120)
    type_id: str = Field(min_length=1, max_length=120)
    offer_id: str = Field(min_length=1, max_length=120)
    price: Decimal = Field(gt=0)
    currency: str = "RUB"


class DryRunResponse(BaseModel):
    id: UUID
    product_id: UUID
    platform: str
    store_reference: str
    payload: dict[str, object]
    validations: list[dict[str, str]]
    digest: str
    status: str
    mode: str = "DRY_RUN"
    external_write: bool = False

    @classmethod
    def from_view(cls, value: DryRunView) -> "DryRunResponse":
        return cls(
            id=value.id,
            product_id=value.product_id,
            platform=value.platform,
            store_reference=value.store_reference,
            payload=value.payload,
            validations=value.validations,
            digest=value.digest,
            status=value.status,
        )


class OzonProviderStatusResponse(BaseModel):
    enabled: bool
    configured: bool
    connected: bool
    store_reference: str
    seller_id: str | None
    seller_name: str | None
    warehouse_count: int
    external_write: bool = False


def get_publication_service(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_context)],
) -> PublicationService:
    return PublicationService(
        request.app.state.container.session_factory,
        organization_id=context.organization_id,
    )


def get_ozon_client(request: Request) -> OzonReadOnlyClient:
    settings = request.app.state.settings
    return OzonReadOnlyClient(
        base_url=settings.ozon_api_base_url,
        client_id=settings.ozon_client_id.get_secret_value(),
        api_key=settings.ozon_api_key.get_secret_value(),
        store_reference=settings.ozon_store_reference,
        timeout_seconds=settings.ozon_timeout_seconds,
    )


@publication_router.get(
    "/ozon/provider-status",
    response_model=OzonProviderStatusResponse,
)
def ozon_provider_status(
    request: Request,
    _context: Annotated[TenantContext, Depends(require_tenant_capability("product:read"))],
    client: Annotated[OzonReadOnlyClient, Depends(get_ozon_client)],
) -> OzonProviderStatusResponse:
    settings = request.app.state.settings
    configured = bool(
        settings.ozon_client_id.get_secret_value()
        and settings.ozon_api_key.get_secret_value()
        and settings.ozon_store_reference.strip()
    )
    if not settings.ozon_read_enabled:
        return OzonProviderStatusResponse(
            enabled=False,
            configured=configured,
            connected=False,
            store_reference=settings.ozon_store_reference,
            seller_id=None,
            seller_name=None,
            warehouse_count=0,
        )
    try:
        snapshot = client.connection_snapshot()
    except OzonReadError as error:
        raise ApiError(
            status_code=502,
            code=error.code,
            message="Ozon 只读连接验证失败",
        ) from error
    return OzonProviderStatusResponse(
        enabled=True,
        configured=True,
        connected=True,
        store_reference=snapshot.store_reference,
        seller_id=snapshot.seller_id,
        seller_name=snapshot.seller_name,
        warehouse_count=snapshot.warehouse_count,
    )


@publication_router.post(
    "/products/{product_id}/publication-dry-runs",
    response_model=DryRunResponse,
    status_code=201,
)
def create_publication_dry_run(
    product_id: UUID,
    payload: CreateDryRunRequest,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("content:approve"))],
    service: Annotated[PublicationService, Depends(get_publication_service)],
    ozon_client: Annotated[OzonReadOnlyClient, Depends(get_ozon_client)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
) -> DryRunResponse:
    ozon_target = None
    if request.app.state.settings.ozon_read_enabled:
        try:
            ozon_target = ozon_client.validate_target(
                store_reference=payload.store_reference,
                description_category_id=payload.category_id,
                type_id=payload.type_id,
            )
        except OzonReadError as error:
            raise ApiError(
                status_code=422,
                code=error.code,
                message="Ozon 店铺或类目只读校验失败",
            ) from error
    try:
        view = service.create_dry_run(
            account_id=context.account_id,
            actor_id=context.account_id,
            product_id=product_id,
            command=CreateDryRun(
                content_package_id=payload.content_package_id,
                image_package_ids=tuple(payload.image_package_ids),
                platform=payload.platform,
                store_reference=payload.store_reference,
                category_id=payload.category_id,
                type_id=payload.type_id,
                offer_id=payload.offer_id,
                price=payload.price,
                currency=payload.currency,
                ozon_target=ozon_target,
            ),
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
        )
    except PublicationError as error:
        status = 404 if error.code.endswith("_NOT_FOUND") else 422
        raise ApiError(status_code=status, code=error.code, message="刊登预检失败") from error
    return DryRunResponse.from_view(view)


@publication_router.get(
    "/products/{product_id}/publication-dry-runs",
    response_model=list[DryRunResponse],
)
def list_publication_dry_runs(
    product_id: UUID,
    context: Annotated[TenantContext, Depends(require_tenant_capability("product:read"))],
    service: Annotated[PublicationService, Depends(get_publication_service)],
) -> list[DryRunResponse]:
    return [
        DryRunResponse.from_view(value)
        for value in service.list_dry_runs(account_id=context.account_id, product_id=product_id)
    ]
