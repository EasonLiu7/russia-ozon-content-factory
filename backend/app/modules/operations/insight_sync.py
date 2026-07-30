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
    PlatformInsightObservation,
    PlatformRawSnapshot,
    PlatformSyncCheckpoint,
    PlatformSyncRun,
)
from app.modules.publication.ozon_provider import OzonInsightSnapshot, OzonReadError
from app.modules.tenancy.session_scope import activate_tenant_session

_RESOURCE_TYPE = "OZON_INSIGHTS"


class InsightClient(Protocol):
    def read_insight_snapshot(self, *, days: int = 30) -> OzonInsightSnapshot: ...


class OzonInsightSyncService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        organization_id: UUID,
        business_space_id: UUID,
        store_id: UUID,
        client: InsightClient,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._sessions = sessions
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
            prior = session.scalar(
                select(PlatformSyncRun).where(
                    PlatformSyncRun.organization_id == self._organization_id,
                    PlatformSyncRun.store_id == self._store_id,
                    PlatformSyncRun.idempotency_key == key,
                )
            )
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
                snapshot = self._client.read_insight_snapshot(days=30)
            except OzonReadError as error:
                run.status = "FAILED"
                run.safe_error_code = error.code
                run.completed_at = self._clock()
                return _result(run)
            observed_at = self._clock()
            values = list(snapshot.observations) + [
                {
                    "source_type": "AVAILABILITY",
                    "external_key": source.lower(),
                    "label": source.replace("_", " ").title(),
                    "status": status,
                    "details": {"source": source, "availability": status},
                }
                for source, status in snapshot.availability.items()
            ]
            for value in values:
                source_type = _text(value.get("source_type")) or "UNKNOWN"
                external_key = _text(value.get("external_key")) or _sha(value)
                current = session.scalar(
                    select(PlatformInsightObservation).where(
                        PlatformInsightObservation.organization_id
                        == self._organization_id,
                        PlatformInsightObservation.store_id == self._store_id,
                        PlatformInsightObservation.source_type == source_type,
                        PlatformInsightObservation.external_key == external_key,
                    )
                )
                details = value.get("details")
                fields = {
                    "label": _text(value.get("label")) or external_key,
                    "status": _text(value.get("status")),
                    "numeric_value": _decimal(value.get("numeric_value")),
                    "details_json": dict(details) if isinstance(details, Mapping) else {},
                    "observed_at": observed_at,
                }
                if current is None:
                    session.add(
                        PlatformInsightObservation(
                            organization_id=self._organization_id,
                            business_space_id=self._business_space_id,
                            store_id=self._store_id,
                            platform_code="OZON",
                            source_type=source_type,
                            external_key=external_key,
                            **fields,
                        )
                    )
                else:
                    for field, field_value in fields.items():
                        setattr(current, field, field_value)
                session.add(
                    PlatformRawSnapshot(
                        organization_id=self._organization_id,
                        business_space_id=self._business_space_id,
                        store_id=self._store_id,
                        sync_run_id=run.id,
                        platform_code="OZON",
                        resource_type=f"{_RESOURCE_TYPE}_{source_type}",
                        external_object_id=external_key,
                        payload_json=dict(value),
                        payload_sha256=_sha(value),
                        observed_at=observed_at,
                    )
                )
            run.items_received = len(values)
            run.items_upserted = len(values)
            run.status = "SUCCEEDED"
            run.completed_at = observed_at
            state: dict[str, object] = {
                "complete": True,
                "availability": snapshot.availability,
                "observations": len(snapshot.observations),
            }
            checkpoint = session.scalar(
                select(PlatformSyncCheckpoint).where(
                    PlatformSyncCheckpoint.organization_id == self._organization_id,
                    PlatformSyncCheckpoint.store_id == self._store_id,
                    PlatformSyncCheckpoint.resource_type == _RESOURCE_TYPE,
                )
            )
            if checkpoint is None:
                session.add(
                    PlatformSyncCheckpoint(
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
                )
            else:
                checkpoint.cursor_state_json = state
                checkpoint.cursor_sha256 = _sha(state)
                checkpoint.watermark_at = observed_at
                checkpoint.last_successful_run_id = run.id
            session.flush()
            return _result(run)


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
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None
