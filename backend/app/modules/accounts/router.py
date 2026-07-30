from __future__ import annotations

import ipaddress
from collections.abc import Callable, Generator, Mapping
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import (
    AuthenticatedPrincipal,
    PasswordPolicyError,
    PasswordService,
)
from app.modules.accounts.repository import AccountRepository
from app.modules.accounts.schemas import ChangePasswordRequest, LoginRequest
from app.modules.accounts.service import (
    AccountSecurityService,
    AuthenticationFailed,
    AuthenticationService,
    AuthenticationUnavailable,
    DatabaseSessionIssuer,
    LoginRateLimited,
    CurrentPasswordInvalid,
    OpsAccessDenied,
    RedisLoginRateLimiter,
    SessionIssuer,
)
from app.modules.audit.service import AuditEventDraft, AuditService

auth_router = APIRouter()


class ApiError(Exception):
    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers


class CapabilityDenied(ApiError):
    """Commits only the already-flushed denial audit before returning 403."""


def get_request_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_database_session(request: Request) -> Generator[Session, None, None]:
    with request.app.state.container.session_factory() as session:
        try:
            yield session
        except CapabilityDenied:
            session.commit()
            raise
        except Exception:
            session.rollback()
            raise
        else:
            session.commit()


def get_session_issuer(
    session: Annotated[Session, Depends(get_database_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> SessionIssuer:
    return DatabaseSessionIssuer.from_settings(session=session, settings=settings)


def get_authentication_service(
    request: Request,
    session: Annotated[Session, Depends(get_database_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> AuthenticationService:
    return AuthenticationService(
        session=session,
        account_repository=AccountRepository(session),
        password_service=PasswordService(),
        session_issuer=DatabaseSessionIssuer.from_settings(session=session, settings=settings),
        login_rate_limiter=RedisLoginRateLimiter(
            redis_client=request.app.state.container.redis_client
        ),
        audit_service=AuditService(),
        required_capability=(
            "ops:access" if settings.build_channel == "ops" else None
        ),
    )


def get_account_security_service(
    session: Annotated[Session, Depends(get_database_session)],
) -> AccountSecurityService:
    return AccountSecurityService(
        session=session,
        account_repository=AccountRepository(session),
        password_service=PasswordService(),
        audit_service=AuditService(),
    )


def get_current_principal(
    request: Request,
    session_issuer: Annotated[SessionIssuer, Depends(get_session_issuer)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> AuthenticatedPrincipal:
    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token is None:
        raise ApiError(status_code=401, code="SESSION_INVALID", message="会话无效或已过期")
    principal = session_issuer.resolve(raw_token=raw_token)
    if principal is None:
        raise ApiError(status_code=401, code="SESSION_INVALID", message="会话无效或已过期")
    return principal


def require_capability(capability: str) -> Callable[..., AuthenticatedPrincipal]:
    def check(
        request: Request,
        principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
        session: Annotated[Session, Depends(get_database_session)],
    ) -> AuthenticatedPrincipal:
        if capability not in principal.capabilities:
            AuditService().append(
                session,
                AuditEventDraft(
                    actor_id=principal.account_id,
                    action="authorization.capability_denied",
                    entity_type="capability",
                    entity_id=capability,
                    request_id=request.state.request_id,
                    before=None,
                    after=None,
                    context={"capability": capability},
                ),
            )
            session.flush()
            raise CapabilityDenied(
                status_code=403,
                code="CAPABILITY_REQUIRED",
                message="当前账号缺少所需能力",
            )
        return principal

    return check


def _request_source(request: Request, settings: Settings) -> str:
    candidate = request.client.host if request.client is not None else "0.0.0.0"
    try:
        peer = ipaddress.ip_address(candidate)
    except ValueError:
        return "0.0.0.0"
    if any(peer in network for network in settings.trusted_proxy_networks):
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            try:
                return str(ipaddress.ip_address(forwarded.rsplit(",", maxsplit=1)[-1].strip()))
            except ValueError:
                pass
    return str(peer)


def _error_response(error: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={"code": error.code, "message": error.message},
        headers=error.headers,
    )


@auth_router.post("/login", status_code=204, response_class=Response, response_model=None)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    service: Annotated[AuthenticationService, Depends(get_authentication_service)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> Response:
    try:
        issued = service.login(
            payload.email,
            payload.password,
            _request_source(request, settings),
            request_id=request.state.request_id,
        )
    except LoginRateLimited as error:
        return _error_response(
            ApiError(
                status_code=429,
                code="LOGIN_RATE_LIMITED",
                message="登录尝试过于频繁，请稍后重试",
                headers={"Retry-After": str(error.retry_after_seconds)},
            )
        )
    except AuthenticationUnavailable:
        return _error_response(
            ApiError(
                status_code=503,
                code="AUTHENTICATION_UNAVAILABLE",
                message="认证服务暂时不可用",
            )
        )
    except AuthenticationFailed:
        return _error_response(
            ApiError(
                status_code=401,
                code="AUTHENTICATION_FAILED",
                message="账号或密码错误",
            )
        )
    except OpsAccessDenied:
        return _error_response(
            ApiError(
                status_code=403,
                code="OPS_ACCESS_REQUIRED",
                message="当前账号没有 OPS 管理权限",
            )
        )
    response.set_cookie(
        key=settings.session_cookie_name,
        value=issued.raw_token,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
        path="/",
    )
    response.status_code = 204
    return response


@auth_router.post(
    "/change-password",
    status_code=204,
    response_class=Response,
    response_model=None,
)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    service: Annotated[
        AccountSecurityService, Depends(get_account_security_service)
    ],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> Response:
    try:
        service.change_password(
            account_id=principal.account_id,
            current_password=payload.current_password,
            new_password=payload.new_password,
            request_id=request.state.request_id,
        )
    except CurrentPasswordInvalid:
        return _error_response(
            ApiError(
                status_code=400,
                code="CURRENT_PASSWORD_INVALID",
                message="当前密码不正确",
            )
        )
    except PasswordPolicyError:
        return _error_response(
            ApiError(
                status_code=422,
                code="PASSWORD_POLICY_INVALID",
                message="新密码必须为 12 至 128 位可打印字符",
            )
        )
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
    )
    response.status_code = 204
    return response


@auth_router.post("/logout", status_code=204, response_class=Response, response_model=None)
def logout(
    request: Request,
    response: Response,
    service: Annotated[AuthenticationService, Depends(get_authentication_service)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> Response:
    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token is not None:
        service.logout(raw_token, request_id=request.state.request_id)
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
    )
    response.status_code = 204
    return response


@auth_router.get("/me")
def me(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
) -> dict[str, object]:
    organizations = [
        {
            "id": str(access.organization_id),
            "name": access.organization_name,
            "slug": access.organization_slug,
            "role": access.role,
            "capabilities": sorted(access.capabilities),
            "business_spaces": [
                {
                    "id": str(space_id),
                    "name": name,
                    "slug": slug,
                    "platform_code": platform_code,
                }
                for space_id, name, slug, platform_code in access.business_spaces
            ],
        }
        for access in principal.organizations
    ]
    return {
        "account_id": str(principal.account_id),
        "email": principal.email_normalized,
        "roles": sorted(principal.roles),
        "capabilities": sorted(principal.capabilities),
        "organizations": organizations,
        "default_organization_id": (
            str(principal.default_organization_id)
            if principal.default_organization_id is not None
            else None
        ),
    }
