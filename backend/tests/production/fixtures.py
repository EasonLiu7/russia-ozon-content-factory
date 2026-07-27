from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from app.modules.accounts.models import Account
from app.modules.catalog.models import CaptureSnapshot, SnapshotSku, Sku, SourceProduct
from app.modules.catalog.types import SkuIdentityKind, SnapshotStatus


def make_account(*, account_id: UUID, email: str) -> Account:
    return Account(id=account_id, email_normalized=email, password_hash="hash")


def make_product(*, account_id: UUID, product_id: UUID, supplier_product_id: str) -> SourceProduct:
    return SourceProduct(
        id=product_id,
        account_id=account_id,
        source_platform="1688",
        supplier_product_id=supplier_product_id,
        canonical_product_url=f"https://detail.1688.com/offer/{supplier_product_id}.html",
    )


def make_snapshot(
    *,
    account_id: UUID,
    product_id: UUID,
    snapshot_id: UUID,
    digest: str,
    status: SnapshotStatus,
) -> CaptureSnapshot:
    now = datetime.now(UTC)
    return CaptureSnapshot(
        id=snapshot_id,
        account_id=account_id,
        source_product_id=product_id,
        semantic_digest=digest,
        manifest_json={},
        status=status,
        first_captured_at=now,
        confirmed_at=now if status is SnapshotStatus.CONFIRMED else None,
    )


def make_sku(
    *,
    account_id: UUID,
    product_id: UUID,
    sku_id: UUID,
    last_seen_snapshot_id: UUID | None,
) -> Sku:
    return Sku(
        id=sku_id,
        account_id=account_id,
        source_product_id=product_id,
        supplier_sku_id=f"supplier-{sku_id.int}",
        identity_kind=SkuIdentityKind.SUPPLIER_ID,
        identity_value=f"supplier-{sku_id.int}",
        last_seen_snapshot_id=last_seen_snapshot_id,
    )


def make_snapshot_sku(
    *,
    account_id: UUID,
    product_id: UUID,
    snapshot_id: UUID,
    snapshot_sku_id: UUID,
    sku_id: UUID,
    attributes_json: list[dict[str, object]],
) -> SnapshotSku:
    return SnapshotSku(
        id=snapshot_sku_id,
        account_id=account_id,
        source_product_id=product_id,
        snapshot_id=snapshot_id,
        sku_id=sku_id,
        supplier_sku_id_observed=f"observed-{sku_id.int}",
        supplier_sku_name_zh=f"SKU {sku_id.int}",
        attributes_json=attributes_json,
        attributes_digest=f"{sku_id.int:064x}"[-64:],
    )
