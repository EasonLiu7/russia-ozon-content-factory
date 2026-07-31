from __future__ import annotations

from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.responses import JSONResponse

from app.modules.accounts.router import ApiError
from app.modules.audit.service import AuditService
from app.modules.evidence.schemas import (
    CreateFactRequest,
    FactDecisionRequest,
    FactListResponse,
    FactPackageResponse,
    FactResponse,
    ResolveConflictRequest,
)
from app.modules.evidence.service import (
    CreateFactCommand,
    EvidenceService,
    EvidenceServiceError,
)
from app.modules.tenancy.dependencies import require_tenant_capability, require_tenant_context
from app.modules.tenancy.service import TenantContext


evidence_router = APIRouter()


def get_evidence_service(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_context)],
) -> EvidenceService:
    return EvidenceService(
        session_factory=request.app.state.container.session_factory,
        audit_service=AuditService(),
        organization_id=context.organization_id,
    )


def _raise_api_error(error: EvidenceServiceError) -> NoReturn:
    if error.code in {"FACT_PRODUCT_NOT_FOUND", "FACT_NOT_FOUND"}:
        raise ApiError(
            status_code=404, code=error.code, message="商品或事实不存在"
        ) from error
    if error.code in {
        "FACT_VERSION_CONFLICT",
        "FACT_IDEMPOTENCY_KEY_REUSED",
    }:
        raise ApiError(
            status_code=409, code=error.code, message="事实版本或幂等请求发生冲突"
        ) from error
    if error.code.startswith("FACT_"):
        raise ApiError(
            status_code=422, code=error.code, message="事实证据不符合业务规则"
        ) from error
    raise error


@evidence_router.get(
    "/products/{product_id}/facts",
    response_model=FactListResponse,
)
def list_facts(
    product_id: UUID,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("product:read"))
    ],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
) -> FactListResponse:
    try:
        return FactListResponse.from_view(
            service.list_facts(account_id=context.account_id, product_id=product_id)
        )
    except EvidenceServiceError as error:
        _raise_api_error(error)


@evidence_router.post(
    "/products/{product_id}/facts",
    response_model=FactResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_fact(
    product_id: UUID,
    payload: CreateFactRequest,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("content:edit"))
    ],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._:-]{1,128}$",
        ),
    ],
) -> FactResponse:
    try:
        view = service.create_fact(
            account_id=context.account_id,
            actor_id=context.account_id,
            product_id=product_id,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
            command=CreateFactCommand(
                fact_key=payload.fact_key,
                value=payload.value,
                normalized_value=payload.normalized_value,
                unit=payload.unit,
                language=payload.language,
                scope=payload.scope,
                sku_id=payload.sku_id,
                source_kind=payload.source_kind,
                source_ref=payload.source_ref,
                confidence=payload.confidence,
                high_risk=payload.high_risk,
            ),
        )
    except EvidenceServiceError as error:
        _raise_api_error(error)
    return FactResponse.from_view(view)


@evidence_router.post(
    "/products/{product_id}/facts/{fact_id}/decisions",
    response_model=FactResponse,
)
def decide_fact(
    product_id: UUID,
    fact_id: UUID,
    payload: FactDecisionRequest,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("content:approve"))
    ],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
) -> FactResponse | JSONResponse:
    try:
        view = service.decide_fact(
            account_id=context.account_id,
            actor_id=context.account_id,
            product_id=product_id,
            fact_id=fact_id,
            action=payload.action,
            expected_version=payload.expected_version,
            reason=payload.reason,
            request_id=request.state.request_id,
        )
    except EvidenceServiceError as error:
        if error.code == "FACT_VERSION_CONFLICT":
            return JSONResponse(
                status_code=409,
                content={
                    "code": error.code,
                    "message": "事实版本已变化",
                    "current_version": error.current_version,
                },
            )
        _raise_api_error(error)
    return FactResponse.from_view(view)


@evidence_router.post(
    "/products/{product_id}/fact-conflicts/resolve",
    response_model=FactResponse,
)
def resolve_conflict(
    product_id: UUID,
    payload: ResolveConflictRequest,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("content:approve"))
    ],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
) -> FactResponse:
    try:
        view = service.resolve_conflict(
            account_id=context.account_id,
            actor_id=context.account_id,
            product_id=product_id,
            chosen_fact_id=payload.chosen_fact_id,
            competing_fact_ids=tuple(payload.competing_fact_ids),
            expected_versions=payload.expected_versions,
            reason=payload.reason,
            request_id=request.state.request_id,
        )
    except EvidenceServiceError as error:
        _raise_api_error(error)
    return FactResponse.from_view(view)


@evidence_router.post(
    "/products/{product_id}/fact-packages",
    response_model=FactPackageResponse,
    status_code=status.HTTP_201_CREATED,
)
def freeze_fact_package(
    product_id: UUID,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("version:freeze"))
    ],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._:-]{1,128}$",
        ),
    ],
) -> FactPackageResponse:
    try:
        view = service.freeze_package(
            account_id=context.account_id,
            actor_id=context.account_id,
            product_id=product_id,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
        )
    except EvidenceServiceError as error:
        _raise_api_error(error)
    return FactPackageResponse.from_view(view)


@evidence_router.get(
    "/products/{product_id}/fact-packages",
    response_model=list[FactPackageResponse],
)
def list_fact_packages(
    product_id: UUID,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("product:read"))
    ],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
) -> list[FactPackageResponse]:
    try:
        return [
            FactPackageResponse.from_view(view)
            for view in service.list_packages(
                account_id=context.account_id, product_id=product_id
            )
        ]
    except EvidenceServiceError as error:
        _raise_api_error(error)
