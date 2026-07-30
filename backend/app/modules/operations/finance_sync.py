from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.operations.catalog_sync import CatalogSyncResult
from app.modules.operations.models import (
    PlatformCashFlow,
    PlatformFinanceTransaction,
    PlatformRawSnapshot,
    PlatformSyncCheckpoint,
    PlatformSyncRun,
)
from app.modules.publication.ozon_provider import OzonFinanceSnapshot, OzonReadError
from app.modules.tenancy.session_scope import activate_tenant_session

_RESOURCE_TYPE = "OZON_FINANCE"


class FinanceClient(Protocol):
    def read_finance_snapshot(self, *, days: int = 30) -> OzonFinanceSnapshot: ...


class OzonFinanceSyncService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        organization_id: UUID,
        business_space_id: UUID,
        store_id: UUID,
        client: FinanceClient,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._sessions = sessions
        self._organization_id = organization_id
        self._business_space_id = business_space_id
        self._store_id = store_id
        self._client = client
        self._clock = clock or (lambda: datetime.now(UTC))

    def sync(self, *, idempotency_key: str, requested_by_account_id: UUID) -> CatalogSyncResult:
        key = idempotency_key.strip()
        if not key:
            raise ValueError("idempotency_key is required")
        with self._sessions.begin() as session:
            activate_tenant_session(session, self._organization_id)
            prior = session.scalar(select(PlatformSyncRun).where(
                PlatformSyncRun.organization_id == self._organization_id,
                PlatformSyncRun.store_id == self._store_id,
                PlatformSyncRun.idempotency_key == key,
            ))
            if prior is not None:
                return _result(prior)
            run = PlatformSyncRun(
                organization_id=self._organization_id,
                business_space_id=self._business_space_id,
                store_id=self._store_id,
                platform_code="OZON",
                resource_type=_RESOURCE_TYPE,
                mode="READ_ONLY",
                status="RUNNING",
                idempotency_key=key,
                requested_by_account_id=requested_by_account_id,
                started_at=self._clock(),
            )
            session.add(run)
            session.flush()
            try:
                snapshot = self._client.read_finance_snapshot(days=30)
            except OzonReadError as error:
                run.status = "FAILED"
                run.safe_error_code = error.code
                run.completed_at = self._clock()
                return _result(run)
            observed_at = self._clock()
            received = len(snapshot.transactions) + len(snapshot.cash_flows)
            upserted = 0
            rejected = 0
            for value in snapshot.transactions:
                external_id = self._upsert_transaction(session, value, observed_at)
                if external_id is None:
                    rejected += 1
                    continue
                self._raw(session, run.id, "TRANSACTION", external_id, value, observed_at)
                upserted += 1
            for index, value in enumerate(snapshot.cash_flows):
                external_id = self._upsert_cash_flow(session, value, index, observed_at)
                if external_id is None:
                    rejected += 1
                    continue
                self._raw(session, run.id, "CASH_FLOW", external_id, value, observed_at)
                upserted += 1
            run.items_received = received
            run.items_upserted = upserted
            run.items_rejected = rejected
            run.status = "PARTIAL" if rejected else "SUCCEEDED"
            run.completed_at = observed_at
            state: dict[str, object] = {
                "complete": True,
                "window_days": 30,
                "transactions": len(snapshot.transactions),
                "cash_flows": len(snapshot.cash_flows),
                "cash_flow_details": len(snapshot.cash_flow_details),
            }
            checkpoint = session.scalar(select(PlatformSyncCheckpoint).where(
                PlatformSyncCheckpoint.organization_id == self._organization_id,
                PlatformSyncCheckpoint.store_id == self._store_id,
                PlatformSyncCheckpoint.resource_type == _RESOURCE_TYPE,
            ))
            if checkpoint is None:
                checkpoint = PlatformSyncCheckpoint(
                    organization_id=self._organization_id,
                    business_space_id=self._business_space_id,
                    store_id=self._store_id,
                    platform_code="OZON",
                    resource_type=_RESOURCE_TYPE,
                    cursor_state_json=state,
                    cursor_sha256=_sha(state),
                    watermark_at=observed_at,
                    last_successful_run_id=run.id,
                )
                session.add(checkpoint)
            else:
                checkpoint.cursor_state_json = state
                checkpoint.cursor_sha256 = _sha(state)
                checkpoint.watermark_at = observed_at
                checkpoint.last_successful_run_id = run.id
            session.flush()
            return _result(run)

    def _upsert_transaction(self, session: Session, value: dict[str, object], observed_at: datetime) -> str | None:
        external_id = _id(value.get("operation_id") or value.get("id"))
        if external_id is None:
            return None
        posting = value.get("posting")
        posting_data = posting if isinstance(posting, Mapping) else {}
        current = session.scalar(select(PlatformFinanceTransaction).where(
            PlatformFinanceTransaction.organization_id == self._organization_id,
            PlatformFinanceTransaction.store_id == self._store_id,
            PlatformFinanceTransaction.external_operation_id == external_id,
        ))
        fields = {
            "external_posting_number": _id(posting_data.get("posting_number") or value.get("posting_number")),
            "operation_type": _text(value.get("operation_type")) or "UNKNOWN",
            "operation_name": _text(value.get("operation_type_name") or value.get("operation_name")),
            "transaction_type": _text(value.get("type") or value.get("transaction_type")),
            "accruals_for_sale": _money(value.get("accruals_for_sale")),
            "sale_commission": _money(value.get("sale_commission")),
            "amount": _money(value.get("amount")),
            "services_json": _dict_list(value.get("services")),
            "items_json": _dict_list(value.get("items")),
            "operation_at": _dt(value.get("operation_date") or value.get("date")),
            "observed_at": observed_at,
        }
        if current is None:
            session.add(PlatformFinanceTransaction(
                organization_id=self._organization_id,
                business_space_id=self._business_space_id,
                store_id=self._store_id,
                platform_code="OZON",
                external_operation_id=external_id,
                **fields,
            ))
        else:
            for key, field_value in fields.items():
                setattr(current, key, field_value)
        return external_id

    def _upsert_cash_flow(self, session: Session, value: dict[str, object], index: int, observed_at: datetime) -> str | None:
        period = _text(value.get("period") or value.get("date")) or f"snapshot-{index}"
        current = session.scalar(select(PlatformCashFlow).where(
            PlatformCashFlow.organization_id == self._organization_id,
            PlatformCashFlow.store_id == self._store_id,
            PlatformCashFlow.period_key == period,
        ))
        fields = {
            "currency_code": _text(value.get("currency_code") or value.get("currency")),
            "opening_balance": _money(value.get("opening_balance")),
            "closing_balance": _money(value.get("closing_balance")),
            "income": _money(value.get("income") or value.get("total_income")),
            "expense": _money(value.get("expense") or value.get("total_expense")),
            "details_json": value,
            "observed_at": observed_at,
        }
        if current is None:
            session.add(PlatformCashFlow(
                organization_id=self._organization_id,
                business_space_id=self._business_space_id,
                store_id=self._store_id,
                platform_code="OZON",
                period_key=period,
                **fields,
            ))
        else:
            for key, field_value in fields.items():
                setattr(current, key, field_value)
        return period

    def _raw(self, session: Session, run_id: UUID, kind: str, external_id: str, value: dict[str, object], observed_at: datetime) -> None:
        session.add(PlatformRawSnapshot(
            organization_id=self._organization_id,
            business_space_id=self._business_space_id,
            store_id=self._store_id,
            sync_run_id=run_id,
            platform_code="OZON",
            resource_type=f"{_RESOURCE_TYPE}_{kind}",
            external_object_id=external_id,
            payload_json=value,
            payload_sha256=_sha(value),
            observed_at=observed_at,
        ))


def _result(run: PlatformSyncRun) -> CatalogSyncResult:
    return CatalogSyncResult(
        run_id=run.id, status=str(run.status), items_received=run.items_received,
        items_upserted=run.items_upserted, items_rejected=run.items_rejected,
        safe_error_code=run.safe_error_code,
    )


def _sha(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _id(value: object) -> str | None:
    if isinstance(value, bool):
        return None
    return str(value).strip() if isinstance(value, (str, int)) and str(value).strip() else None


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _money(value: object) -> Decimal:
    if isinstance(value, bool):
        return Decimal("0")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0")
    return result if result.is_finite() else Decimal("0")


def _dt(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _dict_list(value: object) -> list[dict[str, object]]:
    return [dict(item) for item in value if isinstance(item, Mapping)] if isinstance(value, list) else []
