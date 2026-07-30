from __future__ import annotations

from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.operations.dashboard import build_operations_dashboard
from app.modules.operations.models import (
    AutomationSuggestion,
    AutomationSuggestionDecision,
)

_TEMPLATES: dict[str, tuple[str, str, str]] = {
    "SYNC_FAILURES": (
        "同步任务需要人工复核",
        "存在失败或部分成功的只读同步，继续使用旧数据可能导致错误判断。",
        "检查失败代码，确认凭证和接口状态后重新执行对应只读同步。",
    ),
    "STALE_DATA": (
        "刷新过期运营数据",
        "一个或多个数据域超过 24 小时没有成功水位。",
        "在做选品、定价或库存决策前刷新过期数据域。",
    ),
    "LOW_AVAILABLE_STOCK": (
        "复核可售库存风险",
        "存在现货数量不高于预留数量的 SKU。",
        "人工选择补货、调整分仓或暂停相关刊登；当前不会自动写入平台。",
    ),
}


def generate_suggestions(
    session: Session,
    *,
    organization_id: UUID,
    business_space_id: UUID,
) -> list[AutomationSuggestion]:
    dashboard = build_operations_dashboard(
        session,
        organization_id=organization_id,
        business_space_id=business_space_id,
    )
    alerts = cast(list[dict[str, object]], dashboard["alerts"])
    for alert in alerts:
        code = str(alert["code"])
        template = _TEMPLATES.get(code)
        if template is None:
            continue
        current = session.scalar(
            select(AutomationSuggestion).where(
                AutomationSuggestion.organization_id == organization_id,
                AutomationSuggestion.business_space_id == business_space_id,
                AutomationSuggestion.suggestion_key == code,
            )
        )
        title, rationale, action = template
        if current is None:
            session.add(
                AutomationSuggestion(
                    organization_id=organization_id,
                    business_space_id=business_space_id,
                    suggestion_key=code,
                    category="OPERATIONS",
                    title=title,
                    rationale=rationale,
                    proposed_action=action,
                    risk_level="LOW" if code == "STALE_DATA" else "MEDIUM",
                    source_json=dict(alert),
                    external_write=False,
                    execution_enabled=False,
                )
            )
        else:
            current.source_json = dict(alert)
            current.rationale = rationale
            current.proposed_action = action
    session.flush()
    return list(
        session.scalars(
            select(AutomationSuggestion)
            .where(
                AutomationSuggestion.organization_id == organization_id,
                AutomationSuggestion.business_space_id == business_space_id,
            )
            .order_by(AutomationSuggestion.created_at.desc())
        ).all()
    )


def decide_suggestion(
    session: Session,
    *,
    organization_id: UUID,
    business_space_id: UUID,
    suggestion_id: UUID,
    account_id: UUID,
    decision: str,
    reason: str | None,
    idempotency_key: str,
) -> AutomationSuggestion:
    normalized = decision.strip().upper()
    if normalized not in {"APPROVE", "REJECT"}:
        raise ValueError("decision must be APPROVE or REJECT")
    prior = session.scalar(
        select(AutomationSuggestionDecision).where(
            AutomationSuggestionDecision.organization_id == organization_id,
            AutomationSuggestionDecision.idempotency_key == idempotency_key,
        )
    )
    if prior is not None:
        suggestion = session.get(AutomationSuggestion, prior.suggestion_id)
        if suggestion is None:
            raise LookupError("suggestion not found")
        return suggestion
    suggestion = session.scalar(
        select(AutomationSuggestion).where(
            AutomationSuggestion.id == suggestion_id,
            AutomationSuggestion.organization_id == organization_id,
            AutomationSuggestion.business_space_id == business_space_id,
        )
    )
    if suggestion is None:
        raise LookupError("suggestion not found")
    if suggestion.status != "PROPOSED":
        raise ValueError("suggestion is already decided")
    suggestion.status = "APPROVED" if normalized == "APPROVE" else "REJECTED"
    suggestion.external_write = False
    suggestion.execution_enabled = False
    session.add(
        AutomationSuggestionDecision(
            organization_id=organization_id,
            business_space_id=business_space_id,
            suggestion_id=suggestion.id,
            decision=normalized,
            reason=reason.strip() if reason and reason.strip() else None,
            idempotency_key=idempotency_key,
            decided_by_account_id=account_id,
            external_write=False,
        )
    )
    session.flush()
    return suggestion
