from dataclasses import dataclass
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from fastapi.responses import JSONResponse

from app.core.security import AuthenticatedPrincipal
from app.modules.tenancy.dependencies import require_tenant_context
from app.modules.tenancy.service import TenantContext


@dataclass
class FakeTenancyService:
    expected_account_id: UUID
    expected_organization_id: UUID
    expected_business_space_id: UUID

    def resolve_context(
        self,
        *,
        principal: AuthenticatedPrincipal,
        organization_id: UUID,
        business_space_id: UUID,
    ) -> TenantContext:
        assert principal.account_id == self.expected_account_id
        assert organization_id == self.expected_organization_id
        assert business_space_id == self.expected_business_space_id
        return TenantContext(
            account_id=principal.account_id,
            organization_id=organization_id,
            business_space_id=business_space_id,
            capabilities=frozenset({"product:read"}),
        )


def test_tenant_dependency_requires_both_headers_and_returns_stable_400() -> None:
    app = FastAPI()
    account_id = uuid4()
    principal = AuthenticatedPrincipal(
        account_id=account_id,
        email_normalized="member@example.test",
        roles=frozenset(),
        capabilities=frozenset(),
    )

    @app.get("/protected")
    def protected(
        context: TenantContext = Depends(require_tenant_context),
    ) -> dict[str, str]:
        return {"organization_id": str(context.organization_id)}

    from app.modules.accounts.router import ApiError, get_current_principal
    from app.modules.tenancy.dependencies import get_tenancy_service

    app.dependency_overrides[get_current_principal] = lambda: principal
    app.add_exception_handler(
        ApiError,
        lambda _request, error: JSONResponse(
            status_code=error.status_code,
            content={"code": error.code, "message": error.message},
        ),
    )
    app.dependency_overrides[get_tenancy_service] = lambda: FakeTenancyService(
        account_id, uuid4(), uuid4()
    )
    response = TestClient(app).get("/protected")

    assert response.status_code == 400
    assert response.json()["code"] == "TENANT_CONTEXT_REQUIRED"


def test_tenant_dependency_accepts_valid_uuid_headers() -> None:
    app = FastAPI()
    account_id = uuid4()
    organization_id = uuid4()
    space_id = uuid4()
    principal = AuthenticatedPrincipal(
        account_id=account_id,
        email_normalized="member@example.test",
        roles=frozenset(),
        capabilities=frozenset(),
    )

    @app.get("/protected")
    def protected(
        context: TenantContext = Depends(require_tenant_context),
    ) -> dict[str, str]:
        return {"organization_id": str(context.organization_id)}

    from app.modules.accounts.router import get_current_principal
    from app.modules.tenancy.dependencies import get_tenancy_service

    app.dependency_overrides[get_current_principal] = lambda: principal
    app.dependency_overrides[get_tenancy_service] = lambda: FakeTenancyService(
        account_id, organization_id, space_id
    )
    response = TestClient(app).get(
        "/protected",
        headers={
            "X-Organization-ID": str(organization_id),
            "X-Business-Space-ID": str(space_id),
        },
    )

    assert response.status_code == 200
    assert response.json() == {"organization_id": str(organization_id)}
