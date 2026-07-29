from __future__ import annotations

from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.responses import JSONResponse

from app.modules.accounts.router import ApiError
from app.modules.audit.service import AuditService
from app.modules.sourcing.automation_schemas import (
    CreateRuleRequest,
    RuleResponse,
    RunResponse,
    ToggleRuleRequest,
)
from app.modules.sourcing.automation_service import SourceRuleError, SourceRuleService
from app.modules.sourcing.schemas import (
    AttachSnapshotRequest,
    CreateSourceIntakeRequest,
    SourceIntakeTaskListResponse,
    SourceIntakeTaskResponse,
)
from app.modules.sourcing.service import SourceIntakeError, SourceIntakeService
from app.modules.tenancy.dependencies import require_tenant_capability, require_tenant_context
from app.modules.tenancy.service import TenantContext


sourcing_router = APIRouter()


def get_sourcing_service(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_context)],
) -> SourceIntakeService:
    return SourceIntakeService(
        request.app.state.container.session_factory,
        AuditService(),
        context.organization_id,
    )


def get_rule_service(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_context)],
) -> SourceRuleService:
    return SourceRuleService(
        request.app.state.container.session_factory,
        AuditService(),
        context.organization_id,
    )


def _raise_api_error(error: SourceIntakeError) -> NoReturn:
    if error.code in {"SOURCE_TASK_NOT_FOUND", "SOURCE_ITEM_NOT_FOUND"}:
        raise ApiError(
            status_code=404, code=error.code, message="货源采集任务或明细不存在"
        ) from error
    if error.code in {
        "SOURCE_IDEMPOTENCY_KEY_REUSED",
        "SOURCE_ITEM_VERSION_CONFLICT",
        "SOURCE_ITEM_NOT_WAITING",
    }:
        raise ApiError(
            status_code=409, code=error.code, message="任务状态已变化，请刷新后重试"
        ) from error
    raise ApiError(
        status_code=422, code=error.code, message="货源采集请求不符合业务规则"
    ) from error


def _raise_rule_error(error: SourceRuleError) -> NoReturn:
    if error.code == "SOURCE_RULE_NOT_FOUND":
        raise ApiError(status_code=404, code=error.code, message="采集策略不存在") from error
    if error.code.endswith("CONFLICT") or error.code.endswith("REUSED"):
        raise ApiError(status_code=409, code=error.code, message="采集策略版本或幂等请求冲突") from error
    raise ApiError(status_code=422, code=error.code, message="采集策略不符合业务规则") from error


@sourcing_router.post(
    "/source-intake/tasks",
    response_model=SourceIntakeTaskResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_source_intake_task(
    payload: CreateSourceIntakeRequest,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:create"))],
    service: Annotated[SourceIntakeService, Depends(get_sourcing_service)],
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._:-]{1,128}$",
        ),
    ],
) -> SourceIntakeTaskResponse:
    try:
        view = service.create_link_task(
            account_id=context.account_id,
            actor_id=context.account_id,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
            source_urls=tuple(payload.source_urls),
        )
    except SourceIntakeError as error:
        _raise_api_error(error)
    return SourceIntakeTaskResponse.from_view(view)


@sourcing_router.get(
    "/source-intake/tasks",
    response_model=SourceIntakeTaskListResponse,
)
def list_source_intake_tasks(
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:create"))],
    service: Annotated[SourceIntakeService, Depends(get_sourcing_service)],
) -> SourceIntakeTaskListResponse:
    return SourceIntakeTaskListResponse(
        tasks=[
            SourceIntakeTaskResponse.from_view(view)
            for view in service.list_tasks(account_id=context.account_id)
        ]
    )


@sourcing_router.get(
    "/source-intake/tasks/{task_id}",
    response_model=SourceIntakeTaskResponse,
)
def get_source_intake_task(
    task_id: UUID,
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:create"))],
    service: Annotated[SourceIntakeService, Depends(get_sourcing_service)],
) -> SourceIntakeTaskResponse:
    try:
        view = service.get_task(account_id=context.account_id, task_id=task_id)
    except SourceIntakeError as error:
        _raise_api_error(error)
    return SourceIntakeTaskResponse.from_view(view)


@sourcing_router.post(
    "/source-intake/tasks/{task_id}/items/{item_id}/snapshot",
    response_model=SourceIntakeTaskResponse,
)
def attach_source_snapshot(
    task_id: UUID,
    item_id: UUID,
    payload: AttachSnapshotRequest,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:confirm"))],
    service: Annotated[SourceIntakeService, Depends(get_sourcing_service)],
) -> SourceIntakeTaskResponse | JSONResponse:
    try:
        view = service.attach_snapshot(
            account_id=context.account_id,
            actor_id=context.account_id,
            task_id=task_id,
            item_id=item_id,
            snapshot_id=payload.snapshot_id,
            expected_version=payload.expected_version,
            request_id=request.state.request_id,
        )
    except SourceIntakeError as error:
        if error.code == "SOURCE_ITEM_VERSION_CONFLICT":
            return JSONResponse(
                status_code=409,
                content={
                    "code": error.code,
                    "message": "任务明细版本已变化",
                    "current_version": error.current_version,
                },
            )
        _raise_api_error(error)
    return SourceIntakeTaskResponse.from_view(view)


@sourcing_router.post("/source-collection/rules", response_model=RuleResponse, status_code=201)
def create_collection_rule(
    payload: CreateRuleRequest,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:create"))],
    service: Annotated[SourceRuleService, Depends(get_rule_service)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
) -> RuleResponse:
    try:
        view = service.create(
            account_id=context.account_id,
            actor_id=context.account_id,
            name=payload.name.strip(),
            conditions=payload.conditions.to_domain(),
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
        )
    except SourceRuleError as error:
        _raise_rule_error(error)
    return RuleResponse.from_view(view)


@sourcing_router.get("/source-collection/rules", response_model=list[RuleResponse])
def list_collection_rules(
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:create"))],
    service: Annotated[SourceRuleService, Depends(get_rule_service)],
) -> list[RuleResponse]:
    return [RuleResponse.from_view(value) for value in service.list(context.account_id)]


@sourcing_router.patch("/source-collection/rules/{rule_id}", response_model=RuleResponse)
def toggle_collection_rule(
    rule_id: UUID,
    payload: ToggleRuleRequest,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:create"))],
    service: Annotated[SourceRuleService, Depends(get_rule_service)],
) -> RuleResponse | JSONResponse:
    try:
        view = service.set_enabled(
            account_id=context.account_id,
            actor_id=context.account_id,
            rule_id=rule_id,
            enabled=payload.enabled,
            expected_version=payload.expected_version,
            request_id=request.state.request_id,
        )
    except SourceRuleError as error:
        if error.code == "SOURCE_RULE_VERSION_CONFLICT":
            return JSONResponse(
                status_code=409,
                content={"code": error.code, "message": "策略版本已变化", "current_version": error.current_version},
            )
        _raise_rule_error(error)
    return RuleResponse.from_view(view)


@sourcing_router.post("/source-collection/rules/{rule_id}/runs", response_model=RunResponse, status_code=201)
def start_collection_run(
    rule_id: UUID,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:create"))],
    service: Annotated[SourceRuleService, Depends(get_rule_service)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
) -> RunResponse:
    try:
        view = service.start_run(
            account_id=context.account_id,
            actor_id=context.account_id,
            rule_id=rule_id,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
        )
    except SourceRuleError as error:
        _raise_rule_error(error)
    return RunResponse.from_view(view)


@sourcing_router.get("/source-collection/runs", response_model=list[RunResponse])
def list_collection_runs(
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:create"))],
    service: Annotated[SourceRuleService, Depends(get_rule_service)],
) -> list[RunResponse]:
    return [RunResponse.from_view(value) for value in service.list_runs(context.account_id)]
