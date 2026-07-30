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
    PlatformInventoryBalance,
    PlatformProductPrice,
    PlatformPromotion,
    PlatformRawSnapshot,
    PlatformSyncCheckpoint,
    PlatformSyncRun,
    PlatformWarehouse,
)
from app.modules.publication.ozon_provider import OzonCommerceSnapshot, OzonReadError
from app.modules.tenancy.session_scope import activate_tenant_session

_RESOURCE_TYPE = "OZON_COMMERCE"


class CommerceClient(Protocol):
    def read_commerce_snapshot(self) -> OzonCommerceSnapshot: ...


class OzonCommerceSyncService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        organization_id: UUID,
        business_space_id: UUID,
        store_id: UUID,
        client: CommerceClient,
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
                snapshot = self._client.read_commerce_snapshot()
            except OzonReadError as error:
                run.status = "FAILED"
                run.safe_error_code = error.code
                run.completed_at = self._clock()
                return _result(run)
            observed_at = self._clock()
            records = (
                ("PRICE", snapshot.prices, self._upsert_price),
                ("STOCK", snapshot.stocks, self._upsert_stock),
                ("WAREHOUSE", snapshot.warehouses, self._upsert_warehouse),
                ("PROMOTION", snapshot.promotions, self._upsert_promotion),
            )
            received = sum(len(values) for _, values, _ in records)
            upserted = 0
            rejected = 0
            for kind, values, upsert in records:
                for value in values:
                    external_id = upsert(session, value, observed_at)
                    if external_id is None:
                        rejected += 1
                        continue
                    session.add(
                        PlatformRawSnapshot(
                            organization_id=self._organization_id,
                            business_space_id=self._business_space_id,
                            store_id=self._store_id,
                            sync_run_id=run.id,
                            platform_code="OZON",
                            resource_type=f"{_RESOURCE_TYPE}_{kind}",
                            external_object_id=external_id,
                            payload_json=value,
                            payload_sha256=_sha(value),
                            observed_at=observed_at,
                        )
                    )
                    upserted += 1
            run.items_received = received
            run.items_upserted = upserted
            run.items_rejected = rejected
            run.status = "PARTIAL" if rejected else "SUCCEEDED"
            run.completed_at = observed_at
            state: dict[str, object] = {
                "complete": True,
                "prices": len(snapshot.prices),
                "stocks": len(snapshot.stocks),
                "warehouses": len(snapshot.warehouses),
                "promotions": len(snapshot.promotions),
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

    def _upsert_price(
        self, session: Session, value: dict[str, object], observed_at: datetime
    ) -> str | None:
        product_id = _identifier(value.get("product_id"))
        if product_id is None:
            return None
        price = value.get("price")
        price_values = price if isinstance(price, Mapping) else {}
        current = session.scalar(
            select(PlatformProductPrice).where(
                PlatformProductPrice.organization_id == self._organization_id,
                PlatformProductPrice.store_id == self._store_id,
                PlatformProductPrice.external_product_id == product_id,
            )
        )
        fields = {
            "external_offer_id": _text(value.get("offer_id")),
            "currency_code": _text(price_values.get("currency_code")),
            "retail_price": _decimal(price_values.get("retail_price")),
            "marketing_price": _decimal(price_values.get("marketing_price")),
            "old_price": _decimal(price_values.get("old_price")),
            "min_price": _decimal(price_values.get("min_price")),
            "commissions_json": _dict_list(value.get("commissions")),
            "marketing_actions_json": _dict(value.get("marketing_actions")),
            "observed_at": observed_at,
        }
        if current is None:
            session.add(
                PlatformProductPrice(
                    organization_id=self._organization_id,
                    business_space_id=self._business_space_id,
                    store_id=self._store_id,
                    platform_code="OZON",
                    external_product_id=product_id,
                    **fields,
                )
            )
        else:
            for key, field_value in fields.items():
                setattr(current, key, field_value)
        return product_id

    def _upsert_stock(
        self, session: Session, value: dict[str, object], observed_at: datetime
    ) -> str | None:
        product_id = _identifier(value.get("product_id"))
        stocks = value.get("stocks")
        if product_id is None or not isinstance(stocks, list):
            return None
        valid = False
        for stock in stocks:
            if not isinstance(stock, Mapping):
                continue
            sku = _identifier(stock.get("sku"))
            stock_type = _text(stock.get("type"))
            if sku is None or stock_type is None:
                continue
            current = session.scalar(
                select(PlatformInventoryBalance).where(
                    PlatformInventoryBalance.organization_id
                    == self._organization_id,
                    PlatformInventoryBalance.store_id == self._store_id,
                    PlatformInventoryBalance.external_product_id == product_id,
                    PlatformInventoryBalance.external_sku_id == sku,
                    PlatformInventoryBalance.stock_type == stock_type,
                )
            )
            fields = {
                "external_offer_id": _text(value.get("offer_id")),
                "present_quantity": _nonnegative_int(stock.get("present")),
                "reserved_quantity": _nonnegative_int(stock.get("reserved")),
                "observed_at": observed_at,
            }
            if current is None:
                session.add(
                    PlatformInventoryBalance(
                        organization_id=self._organization_id,
                        business_space_id=self._business_space_id,
                        store_id=self._store_id,
                        platform_code="OZON",
                        external_product_id=product_id,
                        external_sku_id=sku,
                        stock_type=stock_type,
                        **fields,
                    )
                )
            else:
                for key, field_value in fields.items():
                    setattr(current, key, field_value)
            valid = True
        return product_id if valid or stocks == [] else None

    def _upsert_warehouse(
        self, session: Session, value: dict[str, object], observed_at: datetime
    ) -> str | None:
        warehouse_id = _identifier(
            value.get("warehouse_id") or value.get("id")
        )
        if warehouse_id is None:
            return None
        current = session.scalar(
            select(PlatformWarehouse).where(
                PlatformWarehouse.organization_id == self._organization_id,
                PlatformWarehouse.store_id == self._store_id,
                PlatformWarehouse.external_warehouse_id == warehouse_id,
            )
        )
        status = (_text(value.get("status")) or "UNKNOWN").upper()
        if status not in {"ACTIVE", "INACTIVE"}:
            status = "UNKNOWN"
        fields = {
            "display_name": _text(value.get("name")) or warehouse_id,
            "warehouse_type": "RFBS" if value.get("is_rfbs") is True else "FBS",
            "status": status,
            "observed_at": observed_at,
        }
        if current is None:
            session.add(
                PlatformWarehouse(
                    organization_id=self._organization_id,
                    business_space_id=self._business_space_id,
                    store_id=self._store_id,
                    platform_code="OZON",
                    external_warehouse_id=warehouse_id,
                    **fields,
                )
            )
        else:
            for key, field_value in fields.items():
                setattr(current, key, field_value)
        return warehouse_id

    def _upsert_promotion(
        self, session: Session, value: dict[str, object], observed_at: datetime
    ) -> str | None:
        action_id = _identifier(value.get("id"))
        if action_id is None:
            return None
        current = session.scalar(
            select(PlatformPromotion).where(
                PlatformPromotion.organization_id == self._organization_id,
                PlatformPromotion.store_id == self._store_id,
                PlatformPromotion.external_action_id == action_id,
            )
        )
        fields = {
            "title": _text(value.get("title")) or action_id,
            "starts_at": _datetime(value.get("date_start")),
            "ends_at": _datetime(value.get("date_end")),
            "participating_products_count": _nonnegative_int(
                value.get("participating_products_count")
            ),
            "potential_products_count": _nonnegative_int(
                value.get("potential_products_count")
            ),
            "details_json": value,
            "observed_at": observed_at,
        }
        if current is None:
            session.add(
                PlatformPromotion(
                    organization_id=self._organization_id,
                    business_space_id=self._business_space_id,
                    store_id=self._store_id,
                    platform_code="OZON",
                    external_action_id=action_id,
                    **fields,
                )
            )
        else:
            for key, field_value in fields.items():
                setattr(current, key, field_value)
        return action_id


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
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def _identifier(value: object) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (str, int)) and str(value).strip():
        return str(value).strip()
    return None


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _decimal(value: object) -> Decimal | None:
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    return result if result.is_finite() and result >= 0 else None


def _nonnegative_int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int) and value >= 0:
        return value
    return 0


def _dict_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, Mapping)]


def _dict(value: object) -> dict[str, object]:
    return dict(value) if isinstance(value, Mapping) else {}


def _datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
