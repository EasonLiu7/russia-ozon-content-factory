from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.operations.models import (
    PlatformFinanceTransaction,
    PlatformInventoryBalance,
    PlatformOrder,
    PlatformProduct,
    PlatformReturnCase,
    PlatformSyncCheckpoint,
    PlatformSyncRun,
)


def build_operations_dashboard(
    session: Session,
    *,
    organization_id: UUID,
    business_space_id: UUID,
    now: datetime | None = None,
) -> dict[str, object]:
    observed_now = now or datetime.now(UTC)
    scope = (organization_id, business_space_id)
    product_count = _count(session, PlatformProduct, scope)
    order_count = _count(session, PlatformOrder, scope)
    return_count = _count(session, PlatformReturnCase, scope)
    failed_syncs = int(
        session.scalar(
            select(func.count())
            .select_from(PlatformSyncRun)
            .where(
                PlatformSyncRun.organization_id == organization_id,
                PlatformSyncRun.business_space_id == business_space_id,
                PlatformSyncRun.status.in_(("FAILED", "PARTIAL")),
            )
        )
        or 0
    )
    finance_total = session.scalar(
        select(func.coalesce(func.sum(PlatformFinanceTransaction.amount), 0)).where(
            PlatformFinanceTransaction.organization_id == organization_id,
            PlatformFinanceTransaction.business_space_id == business_space_id,
        )
    )
    low_stock = int(
        session.scalar(
            select(func.count())
            .select_from(PlatformInventoryBalance)
            .where(
                PlatformInventoryBalance.organization_id == organization_id,
                PlatformInventoryBalance.business_space_id == business_space_id,
                PlatformInventoryBalance.present_quantity
                <= PlatformInventoryBalance.reserved_quantity,
            )
        )
        or 0
    )
    checkpoints = session.scalars(
        select(PlatformSyncCheckpoint).where(
            PlatformSyncCheckpoint.organization_id == organization_id,
            PlatformSyncCheckpoint.business_space_id == business_space_id,
        )
    ).all()
    freshness = [
        {
            "resource_type": checkpoint.resource_type,
            "watermark_at": checkpoint.watermark_at,
            "updated_at": checkpoint.updated_at,
            "status": _freshness_status(
                checkpoint.watermark_at or checkpoint.updated_at, observed_now
            ),
        }
        for checkpoint in checkpoints
    ]
    alerts: list[dict[str, object]] = []
    if failed_syncs:
        alerts.append(
            {
                "code": "SYNC_FAILURES",
                "severity": "HIGH",
                "title": "存在失败或部分成功的同步任务",
                "count": failed_syncs,
                "recommended_action": "检查同步运行记录并重新执行只读同步",
            }
        )
    stale_count = sum(1 for row in freshness if row["status"] == "STALE")
    if stale_count:
        alerts.append(
            {
                "code": "STALE_DATA",
                "severity": "MEDIUM",
                "title": "部分运营数据已过期",
                "count": stale_count,
                "recommended_action": "刷新对应数据域后再做运营判断",
            }
        )
    if low_stock:
        alerts.append(
            {
                "code": "LOW_AVAILABLE_STOCK",
                "severity": "MEDIUM",
                "title": "库存已被预留量吃满",
                "count": low_stock,
                "recommended_action": "复核补货、下架或库存分配策略",
            }
        )
    return {
        "generated_at": observed_now,
        "metrics": {
            "products": product_count,
            "orders": order_count,
            "returns": return_count,
            "failed_syncs": failed_syncs,
            "low_stock": low_stock,
            "platform_net_result": Decimal(str(finance_total or 0)),
        },
        "freshness": freshness,
        "alerts": alerts,
    }


def _count(session: Session, model: Any, scope: tuple[UUID, UUID]) -> int:
    organization_id, business_space_id = scope
    return int(
        session.scalar(
            select(func.count())
            .select_from(model)
            .where(
                model.organization_id == organization_id,
                model.business_space_id == business_space_id,
            )
        )
        or 0
    )


def _freshness_status(observed_at: datetime, now: datetime) -> str:
    normalized = observed_at if observed_at.tzinfo else observed_at.replace(tzinfo=UTC)
    return "STALE" if normalized < now - timedelta(hours=24) else "FRESH"
