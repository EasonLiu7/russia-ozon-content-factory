import logging
import re
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint

from app.core.config import Settings, get_settings
from app.core.container import AppContainer, build_container
from app.core.logging import configure_logging
from app.modules.accounts.router import ApiError, auth_router
from app.modules.audit.router import audit_router
from app.modules.billing.router import billing_router
from app.modules.content.router import content_router
from app.modules.evidence.router import evidence_router
from app.modules.imports.router import imports_router
from app.modules.image_generation.router import image_generation_router
from app.modules.meta.router import meta_router
from app.modules.operations.router import operations_router
from app.modules.merchandising.router import merchandising_router
from app.modules.selection.router import selection_router
from app.modules.production.router import production_router
from app.modules.publication.router import publication_router
from app.modules.sourcing.router import sourcing_router
from app.modules.storage.router import storage_router, storage_validation_api_error
from app.modules.tenancy.router import tenancy_router

REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
logger = logging.getLogger("app")


def create_app(
    *, settings: Settings | None = None, container: AppContainer | None = None
) -> FastAPI:
    resolved_settings = settings or get_settings()
    resolved_container = container or build_container(resolved_settings)
    configure_logging()
    application = FastAPI(title="俄罗斯 Ozon 商品内容工厂")
    application.state.container = resolved_container
    application.state.settings = resolved_settings
    application.include_router(auth_router, prefix="/api/v1/auth")
    application.include_router(audit_router, prefix="/api/v1/audit-events")
    application.include_router(imports_router, prefix="/api/v1/imports")
    application.include_router(image_generation_router, prefix="/api/v1")
    application.include_router(production_router, prefix="/api/v1")
    application.include_router(publication_router, prefix="/api/v1")
    application.include_router(storage_router, prefix="/api/v1/storage")
    application.include_router(tenancy_router, prefix="/api/v1/organizations")
    application.include_router(billing_router, prefix="/api/v1/billing")
    application.include_router(content_router, prefix="/api/v1")
    application.include_router(evidence_router, prefix="/api/v1")
    application.include_router(sourcing_router, prefix="/api/v1")
    application.include_router(meta_router, prefix="/api/v1/meta")
    application.include_router(operations_router, prefix="/api/v1/operations")
    application.include_router(merchandising_router, prefix="/api/v1/merchandising")
    application.include_router(selection_router, prefix="/api/v1/selection")

    @application.exception_handler(ApiError)
    async def api_error_handler(_request: Request, error: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"code": error.code, "message": error.message},
            headers=error.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, error: RequestValidationError) -> Response:
        if request.url.path.startswith("/api/v1/storage/upload-batches"):
            api_error = storage_validation_api_error(error.errors())
            return JSONResponse(
                status_code=api_error.status_code,
                content={"code": api_error.code, "message": api_error.message},
            )
        return await request_validation_exception_handler(request, error)

    @application.middleware("http")
    async def request_context(request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("X-Request-ID", "")
        if REQUEST_ID_PATTERN.fullmatch(request_id) is None:
            request_id = str(uuid4())
        request.state.request_id = request_id

        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            expected_origin = str(resolved_settings.app_origin).rstrip("/")
            if request.headers.get("Origin") != expected_origin:
                response: Response = JSONResponse(
                    status_code=403,
                    content={"code": "ORIGIN_REJECTED", "message": "请求来源不被允许"},
                )
                response.headers["X-Request-ID"] = request_id
                return response

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "request_completed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
            },
        )
        return response

    @application.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "ozon-content-factory"}

    return application


app = create_app()
