from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.operations.models import (
    PlatformProduct,
    PlatformProductVariant,
    PlatformRawSnapshot,
    PlatformSyncCheckpoint,
    PlatformSyncRun,
)
from app.modules.publication.ozon_provider import (
    OzonCatalogPage,
    OzonCatalogProduct,
    OzonReadError,
)
from app.modules.tenancy.session_scope import activate_tenant_session

_RESOURCE_TYPE = "OZON_CATALOG"


class CatalogClient(Protocol):
    def read_catalog_page(self, *, cursor: str, limit: int = 100) -> OzonCatalogPage: ...


@dataclass(frozen=True, slots=True)
class CatalogSyncResult:
    run_id: UUID
    status: str
    items_received: int
    items_upserted: int
    items_rejected: int
    safe_error_code: str | None


class OzonCatalogSyncService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        organization_id: UUID,
        business_space_id: UUID,
        store_id: UUID,
        client: CatalogClient,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._sessions = session_factory
        self._organization_id = organization_id
        self._business_space_id = business_space_id
        self._store_id = store_id
        self._client = client
        self._clock = clock or (lambda: datetime.now(UTC))

    def sync(
        self,
        *,
        idempotency_key: str,
        requested_by_account_id: UUID,
    ) -> CatalogSyncResult:
        normalized_key = idempotency_key.strip()
        if not normalized_key:
            raise ValueError("idempotency_key is required")
        with self._sessions.begin() as session:
            activate_tenant_session(session, self._organization_id)
            existing = session.scalar(
                select(PlatformSyncRun).where(
                    PlatformSyncRun.organization_id == self._organization_id,
                    PlatformSyncRun.store_id == self._store_id,
                    PlatformSyncRun.idempotency_key == normalized_key,
                )
            )
            if existing is not None:
                return _run_result(existing)
            started_at = self._clock()
            run = PlatformSyncRun(
                organization_id=self._organization_id,
                business_space_id=self._business_space_id,
                store_id=self._store_id,
                platform_code="OZON",
                resource_type=_RESOURCE_TYPE,
                mode="READ_ONLY",
                status="RUNNING",
                idempotency_key=normalized_key,
                requested_by_account_id=requested_by_account_id,
                started_at=started_at,
            )
            session.add(run)
            session.flush()

            cursor = ""
            seen_cursors: set[str] = set()
            received = 0
            upserted = 0
            try:
                while True:
                    if cursor in seen_cursors:
                        run.status = "FAILED"
                        run.safe_error_code = "OZON_CURSOR_REPEATED"
                        run.completed_at = self._clock()
                        return _run_result(run)
                    seen_cursors.add(cursor)
                    page = self._client.read_catalog_page(cursor=cursor, limit=100)
                    for product in page.items:
                        self._upsert_product(
                            session=session,
                            run=run,
                            product=product,
                            observed_at=self._clock(),
                        )
                        received += 1
                        upserted += 1
                    if not page.next_cursor:
                        cursor = ""
                        break
                    cursor = page.next_cursor
            except OzonReadError as error:
                run.status = "FAILED"
                run.safe_error_code = error.code
                run.completed_at = self._clock()
                return _run_result(run)

            run.status = "SUCCEEDED"
            run.items_received = received
            run.items_upserted = upserted
            run.completed_at = self._clock()
            cursor_payload: dict[str, object] = {"cursor": cursor, "complete": True}
            cursor_sha = _json_sha256(cursor_payload)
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
                    cursor_state_json=cursor_payload,
                    cursor_sha256=cursor_sha,
                    watermark_at=run.completed_at,
                    last_successful_run_id=run.id,
                )
                session.add(checkpoint)
            else:
                checkpoint.cursor_state_json = cursor_payload
                checkpoint.cursor_sha256 = cursor_sha
                checkpoint.watermark_at = run.completed_at
                checkpoint.last_successful_run_id = run.id
            session.flush()
            return _run_result(run)

    def _upsert_product(
        self,
        *,
        session: Session,
        run: PlatformSyncRun,
        product: OzonCatalogProduct,
        observed_at: datetime,
    ) -> None:
        current = session.scalar(
            select(PlatformProduct).where(
                PlatformProduct.organization_id == self._organization_id,
                PlatformProduct.store_id == self._store_id,
                PlatformProduct.platform_code == "OZON",
                PlatformProduct.external_product_id == product.product_id,
            )
        )
        values: dict[str, object] = {
            "external_offer_id": product.offer_id,
            "name": product.name,
            "description_category_id": product.description_category_id,
            "type_id": product.type_id,
            "visibility": product.visibility,
            "is_archived": product.archived,
            "moderation_status": product.moderation_status,
            "moderation_message": product.moderation_message,
            "barcodes_json": list(product.barcodes),
            "attributes_json": list(product.attributes),
            "media_json": list(product.media_urls),
            "observed_at": observed_at,
            "last_sync_run_id": run.id,
        }
        if current is None:
            current = PlatformProduct(
                organization_id=self._organization_id,
                business_space_id=self._business_space_id,
                store_id=self._store_id,
                platform_code="OZON",
                external_product_id=product.product_id,
                **values,
            )
            session.add(current)
            session.flush()
        else:
            for key, value in values.items():
                setattr(current, key, value)
        snapshot = PlatformRawSnapshot(
            organization_id=self._organization_id,
            business_space_id=self._business_space_id,
            store_id=self._store_id,
            sync_run_id=run.id,
            platform_code="OZON",
            resource_type=_RESOURCE_TYPE,
            external_object_id=product.product_id,
            payload_json=product.payload,
            payload_sha256=_json_sha256(product.payload),
            observed_at=observed_at,
        )
        session.add(snapshot)
        self._upsert_variants(
            session=session,
            platform_product=current,
            payload=product.payload,
            observed_at=observed_at,
        )

    def _upsert_variants(
        self,
        *,
        session: Session,
        platform_product: PlatformProduct,
        payload: Mapping[str, object],
        observed_at: datetime,
    ) -> None:
        detail = payload.get("detail")
        sources = detail.get("sources") if isinstance(detail, Mapping) else None
        if not isinstance(sources, list):
            return
        for source in sources:
            if not isinstance(source, Mapping):
                continue
            sku = _identifier(source.get("sku"))
            if sku is None:
                continue
            current = session.scalar(
                select(PlatformProductVariant).where(
                    PlatformProductVariant.organization_id == self._organization_id,
                    PlatformProductVariant.store_id == self._store_id,
                    PlatformProductVariant.platform_code == "OZON",
                    PlatformProductVariant.external_sku_id == sku,
                )
            )
            source_json = dict(source)
            if current is None:
                session.add(
                    PlatformProductVariant(
                        organization_id=self._organization_id,
                        business_space_id=self._business_space_id,
                        store_id=self._store_id,
                        platform_product_id=platform_product.id,
                        platform_code="OZON",
                        external_sku_id=sku,
                        variant_kind=_text(source.get("source")),
                        source_json=source_json,
                        observed_at=observed_at,
                    )
                )
            else:
                current.platform_product_id = platform_product.id
                current.variant_kind = _text(source.get("source"))
                current.source_json = source_json
                current.observed_at = observed_at


def _run_result(run: PlatformSyncRun) -> CatalogSyncResult:
    return CatalogSyncResult(
        run_id=run.id,
        status=str(run.status),
        items_received=run.items_received,
        items_upserted=run.items_upserted,
        items_rejected=run.items_rejected,
        safe_error_code=run.safe_error_code,
    )


def _json_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _identifier(value: object) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value > 0:
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None
