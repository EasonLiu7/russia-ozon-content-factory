from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.modules.accounts.router import get_database_session
from app.modules.selection.schemas import (
    SelectionProjectCreate,
    SelectionProjectUpdate,
    SelectionResultClaim,
)
from app.modules.selection.service import (
    SelectionService,
    project_view,
    result_view,
    run_view,
)
from app.modules.tenancy.dependencies import require_tenant_capability
from app.modules.tenancy.service import TenantContext


selection_router = APIRouter()
ReadContext = Annotated[
    TenantContext, Depends(require_tenant_capability("product:read"))
]
WriteContext = Annotated[
    TenantContext, Depends(require_tenant_capability("sku:configure"))
]
Db = Annotated[Session, Depends(get_database_session)]


@selection_router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_selection_project(
    payload: SelectionProjectCreate,
    context: WriteContext,
    session: Db,
) -> dict[str, object]:
    service = SelectionService(session=session, context=context)
    return project_view(service.create_project(payload))


@selection_router.get("/projects")
def list_selection_projects(
    context: ReadContext,
    session: Db,
) -> dict[str, object]:
    items = [
        project_view(project)
        for project in SelectionService(session=session, context=context).list_projects()
    ]
    return {"items": items, "total": len(items), "external_write": False}


@selection_router.patch("/projects/{project_id}")
def update_selection_project(
    project_id: UUID,
    payload: SelectionProjectUpdate,
    context: WriteContext,
    session: Db,
) -> dict[str, object]:
    service = SelectionService(session=session, context=context)
    return project_view(service.update_project(project_id, payload))


@selection_router.post(
    "/projects/{project_id}/runs", status_code=status.HTTP_201_CREATED
)
def create_selection_run(
    project_id: UUID,
    context: WriteContext,
    session: Db,
) -> dict[str, object]:
    service = SelectionService(session=session, context=context)
    return run_view(service.create_run(project_id))


@selection_router.get("/runs")
def list_selection_runs(
    context: ReadContext,
    session: Db,
    project_id: UUID | None = Query(default=None),
) -> dict[str, object]:
    items = [
        run_view(run)
        for run in SelectionService(
            session=session, context=context
        ).list_runs(project_id)
    ]
    return {"items": items, "total": len(items), "external_write": False}


@selection_router.get("/runs/{run_id}/results")
def list_selection_results(
    run_id: UUID,
    context: ReadContext,
    session: Db,
) -> dict[str, object]:
    items = [
        result_view(result)
        for result in SelectionService(
            session=session, context=context
        ).list_results(run_id)
    ]
    return {"items": items, "total": len(items), "external_write": False}


@selection_router.post("/results/{result_id}/claim")
def claim_selection_result(
    result_id: UUID,
    payload: SelectionResultClaim,
    context: WriteContext,
    session: Db,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key")
    ] = None,
) -> dict[str, object]:
    return SelectionService(session=session, context=context).claim_result(
        result_id=result_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )
