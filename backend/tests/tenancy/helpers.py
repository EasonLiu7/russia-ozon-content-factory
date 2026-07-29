from collections.abc import Callable

from typing import Annotated

from fastapi import Depends, FastAPI

from app.core.security import AuthenticatedPrincipal
from app.modules.tenancy.constants import (
    INTERNAL_BUSINESS_SPACE_ID,
    INTERNAL_ORGANIZATION_ID,
)
from app.modules.tenancy.dependencies import require_tenant_context
from app.modules.tenancy.service import TenantContext
from app.modules.accounts.router import get_current_principal


def install_tenant_override(
    application: FastAPI,
    principal: Callable[[], AuthenticatedPrincipal],
) -> None:
    del principal

    def context(
        current: Annotated[
            AuthenticatedPrincipal, Depends(get_current_principal)
        ],
    ) -> TenantContext:
        return TenantContext(
            account_id=current.account_id,
            organization_id=INTERNAL_ORGANIZATION_ID,
            business_space_id=INTERNAL_BUSINESS_SPACE_ID,
            capabilities=current.capabilities,
        )

    application.dependency_overrides[require_tenant_context] = context
