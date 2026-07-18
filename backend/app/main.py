import logging
import re
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint

from app.core.config import Settings, get_settings
from app.core.container import AppContainer, build_container
from app.core.logging import configure_logging
from app.modules.accounts.router import ApiError, auth_router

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

    @application.exception_handler(ApiError)
    async def api_error_handler(_request: Request, error: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"code": error.code, "message": error.message},
            headers=error.headers,
        )

    @application.middleware("http")
    async def request_context(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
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
