from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.catalog.canonicalization import canonicalize_manifest
from app.modules.catalog.service import (
    BeginCapture,
    CatalogServiceError,
    CatalogSnapshotService,
)
from app.modules.catalog.types import CatalogErrorCode, CaptureOutcome
from app.modules.storage.models import UploadBatch, UploadBatchStatus, UploadItem, UploadItemStatus


@pytest.fixture()
def catalog_database() -> tuple[sessionmaker[Session], UUID]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    account_id = uuid4()
    with factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"recovery-{account_id}@example.test",
                password_hash="test-only-hash",
            )
        )
    try:
        yield factory, account_id
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def _manifest() -> dict[str, object]:
    return {
        "schema_version": "1.1",
        "source": {
            "platform": "1688",
            "product_url": "https://detail.1688.com/offer/123456.html?secret=value",
            "supplier_product_id": "123456",
            "captured_at": "2026-07-20T00:00:00Z",
            "collector_version": "collector-1",
        },
        "product": {"title_zh": "测试商品"},
        "skus": [
            {
                "supplier_sku_id": "sku-1",
                "attributes": [{"name_zh": "颜色", "value_zh": "红色"}],
                "asset_client_ids": ["image-1"],
                "price_cny": "12.50",
                "minimum_order_quantity": 2,
            }
        ],
        "assets": [
            {
                "client_id": "image-1",
                "kind": "sku_image",
                "filename": "one.jpg",
                "sha256": "a" * 64,
                "content_type": "image/jpeg",
                "byte_size": 1,
                "source_url": "https://detail.1688.com/image/one.jpg?secret=value",
                "width_px": 100,
                "height_px": 100,
            }
        ],
    }


def _confirmed_batch(factory: sessionmaker[Session], account_id: UUID) -> UploadBatch:
    now = datetime.now(UTC)
    batch = UploadBatch(
        id=uuid4(),
        snapshot_id=uuid4(),
        account_id=account_id,
        source_platform="1688",
        supplier_product_id="123456",
        idempotency_key=f"recovery-{uuid4()}",
        request_digest="a" * 64,
        status=UploadBatchStatus.CONFIRMED,
        item_count=1,
        total_byte_size=1,
        cleanup_after=now + timedelta(days=1),
        confirmed_at=now,
    )
    batch.items = [
        UploadItem(
            id=uuid4(),
            client_id="image-1",
            object_key="object/recovery",
            original_filename="one.jpg",
            content_type="image/jpeg",
            byte_size=1,
            sha256_hex="a" * 64,
            checksum_sha256_base64="x" * 44,
            status=UploadItemStatus.CONFIRMED,
            confirmed_at=now,
        )
    ]
    with factory.begin() as session:
        session.add(batch)
    return batch


def _command(manifest: dict[str, object], upload_batch_id: UUID) -> BeginCapture:
    return BeginCapture(
        source_platform="1688",
        supplier_product_id="123456",
        canonical_product_url="https://detail.1688.com/offer/123456.html?tracking=value",
        captured_at=datetime(2026, 7, 20, tzinfo=UTC),
        collector_version="collector-1",
        submitted_manifest_digest=canonicalize_manifest(manifest).semantic_digest,
        upload_batch_id=upload_batch_id,
    )


def test_get_or_begin_attempt_reuses_upload_batch_attempt(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    batch = _confirmed_batch(factory, account_id)
    catalog_service = CatalogSnapshotService(factory)
    command = _command(manifest, batch.id)

    first = catalog_service.get_or_begin_attempt(account_id=account_id, command=command)
    second = catalog_service.get_or_begin_attempt(account_id=account_id, command=command)

    assert second == first


def test_idempotent_finish_accepts_same_result_but_rejects_different_snapshot(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    batch = _confirmed_batch(factory, account_id)
    catalog_service = CatalogSnapshotService(factory)
    attempt_id = catalog_service.begin_attempt(
        account_id=account_id,
        command=_command(manifest, batch.id),
    )
    result = catalog_service.persist_or_reuse_snapshot(
        account_id=account_id,
        attempt_id=attempt_id,
        manifest=manifest,
    )
    catalog_service.finish_attempt(
        account_id=account_id,
        attempt_id=attempt_id,
        outcome=CaptureOutcome.CREATED_SNAPSHOT,
        snapshot_id=result.snapshot_id,
        failure_code=None,
    )

    catalog_service.finish_attempt_idempotently(
        account_id=account_id,
        attempt_id=attempt_id,
        outcome=CaptureOutcome.CREATED_SNAPSHOT,
        snapshot_id=result.snapshot_id,
        failure_code=None,
    )
    with pytest.raises(CatalogServiceError) as error:
        catalog_service.finish_attempt_idempotently(
            account_id=account_id,
            attempt_id=attempt_id,
            outcome=CaptureOutcome.REUSED_SNAPSHOT,
            snapshot_id=uuid4(),
            failure_code=None,
        )
    assert error.value.code is CatalogErrorCode.VERSION_CONFLICT
