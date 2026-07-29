from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.modules.accounts.router import ApiError, get_database_session
from app.modules.billing.repository import BillingRepository
from app.modules.billing.schemas import BillingOverview
from app.modules.billing.plans import PLAN_CATALOG, PLAN_CATALOG_VERSION
from app.modules.billing.service import BillingResourceNotFound, BillingService
from app.modules.tenancy.dependencies import require_tenant_context
from app.modules.tenancy.service import TenantContext


billing_router = APIRouter()


@billing_router.get("/plans")
def billing_plans() -> dict[str, object]:
    return {
        "catalog_version": PLAN_CATALOG_VERSION,
        "currency": "CNY",
        "billing_period": "MONTH",
        "ai_usage_included": False,
        "storage_usage_included": False,
        "payment_enabled": False,
        "checkout_provider": None,
        "plans": [
            {
                "code": plan.code,
                "name": plan.name,
                "monthly_price_cny": plan.monthly_price_cny,
                "included_members": plan.included_members,
                "included_stores": plan.included_stores,
                "included_automation_runs": plan.included_automation_runs,
                "support_level": plan.support_level,
            }
            for plan in PLAN_CATALOG
        ],
    }


def get_billing_service(
    session: Annotated[Session, Depends(get_database_session)],
    _context: Annotated[TenantContext, Depends(require_tenant_context)],
) -> BillingService:
    return BillingService(session, BillingRepository(session))


@billing_router.get("/overview", response_model=BillingOverview)
def billing_overview(
    context: Annotated[TenantContext, Depends(require_tenant_context)],
    service: Annotated[BillingService, Depends(get_billing_service)],
) -> BillingOverview:
    try:
        return service.overview(context.organization_id)
    except BillingResourceNotFound as error:
        raise ApiError(
            status_code=404,
            code="RESOURCE_NOT_FOUND",
            message="资源不存在",
        ) from error
