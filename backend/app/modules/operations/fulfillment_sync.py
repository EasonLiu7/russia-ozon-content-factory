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
    PlatformOrder,
    PlatformRawSnapshot,
    PlatformReturnCase,
    PlatformSyncCheckpoint,
    PlatformSyncRun,
)
from app.modules.publication.ozon_provider import (
    OzonFulfillmentSnapshot,
    OzonReadError,
)
from app.modules.tenancy.session_scope import activate_tenant_session

_RESOURCE_TYPE = "OZON_FULFILLMENT"


class FulfillmentClient(Protocol):
    def read_fulfillment_snapshot(
        self, *, days: int = 30
    ) -> OzonFulfillmentSnapshot: ...


class OzonFulfillmentSyncService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        organization_id: UUID,
        business_space_id: UUID,
        store_id: UUID,
        client: FulfillmentClient,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._sessions = session_factory
        self._organization_id = organization_id
        self._business_space_id = business_space_id
        self._store_id = store_id
        self._client = client
        self._clock = clock or (lambda: datetime.now(UTC))

    def sync(
        self, *, idempotency_key: str, requested_by_account_id: UUID
    ) -> CatalogSyncResult:
        key = idempotency_key.strip()
        if not key:
            raise ValueError("idempotency_key is required")
        with self._sessions.begin() as session:
            activate_tenant_session(session, self._organization_id)
            existing = session.scalar(
                select(PlatformSyncRun).where(
                    PlatformSyncRun.organization_id == self._organization_id,
                    PlatformSyncRun.store_id == self._store_id,
                    PlatformSyncRun.idempotency_key == key,
                )
            )
            if existing is not None:
                return _result(existing)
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
                snapshot = self._client.read_fulfillment_snapshot(days=30)
            except OzonReadError as error:
                run.status = "FAILED"
                run.safe_error_code = error.code
                run.completed_at = self._clock()
                return _result(run)
            observed_at = self._clock()
            received = (
                len(snapshot.fbs_postings)
                + len(snapshot.fbo_postings)
                + len(snapshot.returns)
            )
            upserted = 0
            rejected = 0
            for mode, postings in (
                ("FBS", snapshot.fbs_postings),
                ("FBO", snapshot.fbo_postings),
            ):
                for payload in postings:
                    external_id = self._upsert_order(
                        session, payload, mode, observed_at
                    )
                    if external_id is None:
                        rejected += 1
                        continue
                    self._snapshot(session, run.id, "ORDER", external_id, payload, observed_at)
                    upserted += 1
            for payload in snapshot.returns:
                external_id = self._upsert_return(session, payload, observed_at)
                if external_id is None:
                    rejected += 1
                    continue
                self._snapshot(session, run.id, "RETURN", external_id, payload, observed_at)
                upserted += 1
            run.items_received = received
            run.items_upserted = upserted
            run.items_rejected = rejected
            run.status = "PARTIAL" if rejected else "SUCCEEDED"
            run.completed_at = observed_at
            state: dict[str, object] = {
                "complete": True,
                "window_days": 30,
                "fbs": len(snapshot.fbs_postings),
                "fbo": len(snapshot.fbo_postings),
                "returns": len(snapshot.returns),
            }
            checkpoint = session.scalar(
                select(PlatformSyncCheckpoint).where(
                    PlatformSyncCheckpoint.organization_id == self._organization_id,
                    PlatformSyncCheckpoint.store_id == self._store_id,
                    PlatformSyncCheckpoint.resource_type == _RESOURCE_TYPE,
                )
            )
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

    def _upsert_order(
        self,
        session: Session,
        value: dict[str, object],
        mode: str,
        observed_at: datetime,
    ) -> str | None:
        posting_number = _id(value.get("posting_number"))
        if posting_number is None:
            return None
        cancellation = value.get("cancellation")
        cancellation_data = cancellation if isinstance(cancellation, Mapping) else {}
        analytics = value.get("analytics_data")
        analytics_data = analytics if isinstance(analytics, Mapping) else {}
        current = session.scalar(
            select(PlatformOrder).where(
                PlatformOrder.organization_id == self._organization_id,
                PlatformOrder.store_id == self._store_id,
                PlatformOrder.external_posting_number == posting_number,
            )
        )
        fields = {
            "external_order_id": _id(
                value.get("order_id") or analytics_data.get("order_id")
            ),
            "fulfillment_mode": mode,
            "status": _text(value.get("status")) or "UNKNOWN",
            "substatus": _text(value.get("substatus")),
            "cancellation_reason": _text(
                cancellation_data.get("cancel_reason")
                or cancellation_data.get("cancellation_reason")
            ),
            "in_process_at": _dt(value.get("in_process_at")),
            "shipment_at": _dt(
                value.get("shipment_date") or value.get("delivering_date")
            ),
            "delivered_at": _dt(value.get("delivered_at")),
            "products_json": _dict_list(value.get("products")),
            "financial_json": _dict_list(value.get("financial_data")),
            "observed_at": observed_at,
        }
        if current is None:
            session.add(
                PlatformOrder(
                    organization_id=self._organization_id,
                    business_space_id=self._business_space_id,
                    store_id=self._store_id,
                    platform_code="OZON",
                    external_posting_number=posting_number,
                    **fields,
                )
            )
        else:
            for key, field_value in fields.items():
                setattr(current, key, field_value)
        return posting_number

    def _upsert_return(
        self, session: Session, value: dict[str, object], observed_at: datetime
    ) -> str | None:
        return_id = _id(value.get("id") or value.get("return_id"))
        if return_id is None:
            return None
        amount_value = value.get("refund_amount") or value.get("amount")
        if isinstance(amount_value, Mapping):
            currency = _text(amount_value.get("currency_code") or amount_value.get("currency"))
            amount = _decimal(amount_value.get("value") or amount_value.get("amount"))
        else:
            currency = _text(value.get("currency_code"))
            amount = _decimal(amount_value)
        current = session.scalar(
            select(PlatformReturnCase).where(
                PlatformReturnCase.organization_id == self._organization_id,
                PlatformReturnCase.store_id == self._store_id,
                PlatformReturnCase.external_return_id == return_id,
            )
        )
        fields = {
            "external_posting_number": _id(
                value.get("posting_number") or value.get("posting")
            ),
            "status": _text(value.get("status")) or "UNKNOWN",
            "return_reason": _text(value.get("return_reason") or value.get("reason")),
            "return_date": _dt(value.get("return_date") or value.get("created_at")),
            "refund_amount": amount,
            "currency_code": currency,
            "details_json": value,
            "observed_at": observed_at,
        }
        if current is None:
            session.add(
                PlatformReturnCase(
                    organization_id=self._organization_id,
                    business_space_id=self._business_space_id,
                    store_id=self._store_id,
                    platform_code="OZON",
                    external_return_id=return_id,
                    **fields,
                )
            )
        else:
            for key, field_value in fields.items():
                setattr(current, key, field_value)
        return return_id

    def _snapshot(
        self,
        session: Session,
        run_id: UUID,
        kind: str,
        external_id: str,
        value: dict[str, object],
        observed_at: datetime,
    ) -> None:
        session.add(
            PlatformRawSnapshot(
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
            )
        )


def _result(run: PlatformSyncRun) -> CatalogSyncResult:
    return CatalogSyncResult(
        run_id=run.id,
        status=str(run.status),
        items_received=run.items_received,
        items_upserted=run.items_upserted,
        items_rejected=run.items_rejected,
        safe_error_code=run.safe_error_code,
    )


def _sha(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _id(value: object) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (str, int)) and str(value).strip():
        return str(value).strip()
    return None


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _dt(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _decimal(value: object) -> Decimal | None:
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    return result if result.is_finite() and result >= 0 else None


def _dict_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, Mapping)]
