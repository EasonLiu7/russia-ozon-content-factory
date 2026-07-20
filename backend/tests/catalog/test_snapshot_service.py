from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.catalog.canonicalization import canonicalize_manifest
from app.modules.catalog.models import (
    Asset,
    CaptureAttempt,
    CaptureSnapshot,
    SnapshotSku,
    SnapshotSkuAsset,
    Sku,
    SourceProduct,
)
from app.modules.catalog.repository import CatalogRepository
from app.modules.catalog.service import (
    BeginCapture,
    CatalogServiceError,
    CatalogSnapshotService,
)
from app.modules.catalog.types import (
    CatalogErrorCode,
    CaptureOutcome,
    SkuIdentityKind,
    SkuLifecycleStatus,
    SnapshotStatus,
)
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)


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
                email_normalized=f"catalog-{account_id}@example.test",
                password_hash="test-only-hash",
            )
        )
    try:
        yield factory, account_id
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def _manifest(
    *,
    supplier_sku_name_zh: str | None = None,
    supplier_sku_id: str | None = "sku-1",
) -> dict[str, object]:
    sku: dict[str, object] = {
        "attributes": [{"name_zh": "颜色", "value_zh": "红色"}],
        "asset_client_ids": ["image-1"],
        "price_cny": "12.50",
        "minimum_order_quantity": 2,
    }
    if supplier_sku_id is not None:
        sku["supplier_sku_id"] = supplier_sku_id
    if supplier_sku_name_zh is not None:
        sku["supplier_sku_name_zh"] = supplier_sku_name_zh
    return {
        "schema_version": "1.1",
        "source": {
            "platform": "1688",
            "product_url": "https://detail.1688.com/offer/123456.html?spm=secret",
            "supplier_product_id": "123456",
            "captured_at": "2026-07-20T00:00:00Z",
            "collector_version": "collector-1",
        },
        "product": {"title_zh": "测试商品"},
        "skus": [sku],
        "assets": [
            {
                "client_id": "image-1",
                "kind": "sku_image",
                "filename": "one.jpg",
                "sha256": "a" * 64,
                "content_type": "image/jpeg",
                "byte_size": 1,
                "source_url": "https://detail.1688.com/image/one.jpg?token=secret",
                "width_px": 100,
                "height_px": 100,
            }
        ],
    }


def _confirmed_batch(
    factory: sessionmaker[Session], account_id: UUID, *, object_suffix: str
) -> UploadBatch:
    now = datetime(2026, 7, 20, tzinfo=UTC)
    batch = UploadBatch(
        id=uuid4(), snapshot_id=uuid4(), account_id=account_id,
        source_platform="1688", supplier_product_id="123456",
        idempotency_key=f"batch-{object_suffix}", request_digest=object_suffix.zfill(64)[-64:],
        status=UploadBatchStatus.CONFIRMED, item_count=1, total_byte_size=1,
        cleanup_after=now + timedelta(days=1), confirmed_at=now,
    )
    batch.items = [
        UploadItem(
            id=uuid4(), client_id="image-1", object_key=f"object/{object_suffix}",
            original_filename="one.jpg", content_type="image/jpeg", byte_size=1,
            sha256_hex="a" * 64, checksum_sha256_base64="x" * 44,
            status=UploadItemStatus.CONFIRMED, confirmed_at=now,
        )
    ]
    with factory.begin() as session:
        session.add(batch)
    return batch


def _command(manifest: dict[str, object], upload_batch_id: UUID | None) -> BeginCapture:
    return BeginCapture(
        source_platform="1688",
        supplier_product_id="123456",
        canonical_product_url="https://detail.1688.com/offer/123456.html?tracking=secret",
        captured_at=datetime(2026, 7, 20, tzinfo=UTC),
        collector_version="collector-1",
        submitted_manifest_digest=canonicalize_manifest(manifest).semantic_digest,
        upload_batch_id=upload_batch_id,
    )


def test_service_commits_three_short_transactions_and_preserves_missing_sku_name(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    original = deepcopy(manifest)
    batch = _confirmed_batch(factory, account_id, object_suffix="first")
    def clock() -> datetime:
        return datetime(2026, 7, 20, 1, tzinfo=UTC)
    service = CatalogSnapshotService(factory, clock=clock)

    attempt_id = service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )
    with factory() as session:
        assert session.get(CaptureAttempt, attempt_id) is not None

    result = service.persist_or_reuse_snapshot(
        account_id=account_id, attempt_id=attempt_id, manifest=manifest
    )
    assert result.reused is False
    service.finish_attempt(
        account_id=account_id,
        attempt_id=attempt_id,
        outcome=CaptureOutcome.CREATED_SNAPSHOT,
        snapshot_id=result.snapshot_id,
        failure_code=None,
    )

    with factory() as session:
        snapshot = session.get(CaptureSnapshot, result.snapshot_id)
        attempt = session.get(CaptureAttempt, attempt_id)
        stored_sku = session.scalar(select(Sku))
        snapshot_sku = session.scalar(select(SnapshotSku))
        asset = session.scalar(select(Asset))
        assert snapshot is not None and snapshot.status is SnapshotStatus.CONFIRMED
        assert snapshot.confirmed_at is not None
        assert snapshot.confirmed_at.replace(tzinfo=UTC) == clock()
        assert attempt is not None and attempt.outcome is CaptureOutcome.CREATED_SNAPSHOT
        assert stored_sku is not None
        assert stored_sku.identity_kind is SkuIdentityKind.SUPPLIER_ID
        assert stored_sku.lifecycle_status is SkuLifecycleStatus.ACTIVE
        assert stored_sku.identity_needs_review is False
        assert snapshot_sku is not None and snapshot_sku.supplier_sku_name_zh is None
        assert asset is not None and asset.object_key == "object/first"
        assert asset.source_url_canonical == "https://detail.1688.com/image/one.jpg"
        assert session.scalar(select(func.count()).select_from(SnapshotSkuAsset)) == 1
    assert manifest == original


def test_same_semantics_reuses_confirmed_snapshot_but_preserves_new_attempt_batch(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest(supplier_sku_name_zh="红色")
    service = CatalogSnapshotService(factory)
    first_batch = _confirmed_batch(factory, account_id, object_suffix="one")
    first_attempt = service.begin_attempt(
        account_id=account_id, command=_command(manifest, first_batch.id)
    )
    first = service.persist_or_reuse_snapshot(
        account_id=account_id, attempt_id=first_attempt, manifest=manifest
    )
    service.finish_attempt(
        account_id=account_id, attempt_id=first_attempt,
        outcome=CaptureOutcome.CREATED_SNAPSHOT, snapshot_id=first.snapshot_id,
        failure_code=None,
    )

    second_batch = _confirmed_batch(factory, account_id, object_suffix="two")
    second_attempt = service.begin_attempt(
        account_id=account_id, command=_command(manifest, second_batch.id)
    )
    second = service.persist_or_reuse_snapshot(
        account_id=account_id, attempt_id=second_attempt, manifest=manifest
    )
    assert second.reused is True and second.snapshot_id == first.snapshot_id
    service.finish_attempt(
        account_id=account_id, attempt_id=second_attempt,
        outcome=CaptureOutcome.REUSED_SNAPSHOT, snapshot_id=second.snapshot_id,
        failure_code=None,
    )

    with factory() as session:
        attempt = session.get(CaptureAttempt, second_attempt)
        assert attempt is not None and attempt.upload_batch_id == second_batch.id
        assert session.scalar(select(func.count()).select_from(CaptureSnapshot)) == 1
        assert session.scalar(select(func.count()).select_from(Sku)) == 1


def test_persist_reads_source_without_serializing_the_whole_product(
    catalog_database: tuple[sessionmaker[Session], UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    batch = _confirmed_batch(factory, account_id, object_suffix="source-read-lock")
    service = CatalogSnapshotService(factory)
    attempt_id = service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )
    original = CatalogRepository.source_product_by_id
    lock_requests: list[bool] = []

    def observed_source_read(
        repository: CatalogRepository,
        *,
        account_id: UUID,
        source_product_id: UUID,
        for_update: bool = False,
    ) -> SourceProduct | None:
        lock_requests.append(for_update)
        return original(
            repository,
            account_id=account_id,
            source_product_id=source_product_id,
            for_update=for_update,
        )

    monkeypatch.setattr(CatalogRepository, "source_product_by_id", observed_source_read)
    service.persist_or_reuse_snapshot(
        account_id=account_id, attempt_id=attempt_id, manifest=manifest
    )

    assert lock_requests == [False]


def test_snapshot_failure_keeps_pending_attempt_and_can_finish_failed_without_leaking_input(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    batch = _confirmed_batch(factory, account_id, object_suffix="failure")
    service = CatalogSnapshotService(factory)
    attempt_id = service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )
    bad_manifest = deepcopy(manifest)
    assets = bad_manifest["assets"]
    assert isinstance(assets, list) and isinstance(assets[0], dict)
    assets[0]["sha256"] = "b" * 64

    with pytest.raises(CatalogServiceError) as raised:
        service.persist_or_reuse_snapshot(
            account_id=account_id, attempt_id=attempt_id, manifest=bad_manifest
        )
    assert raised.value.code is CatalogErrorCode.SEMANTIC_DIGEST_CONFLICT
    assert "token=secret" not in str(raised.value)
    with factory() as session:
        attempt = session.get(CaptureAttempt, attempt_id)
        assert attempt is not None and attempt.outcome is CaptureOutcome.PENDING
        assert session.scalar(select(func.count()).select_from(CaptureSnapshot)) == 0

    service.finish_attempt(
        account_id=account_id, attempt_id=attempt_id,
        outcome=CaptureOutcome.FAILED, snapshot_id=None,
        failure_code=CatalogErrorCode.SEMANTIC_DIGEST_CONFLICT.value,
    )
    with factory() as session:
        attempt = session.get(CaptureAttempt, attempt_id)
        assert attempt is not None and attempt.outcome is CaptureOutcome.FAILED


def test_preupload_attempt_can_only_reuse_and_duplicate_finish_is_version_conflict(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    service = CatalogSnapshotService(factory)
    attempt_id = service.begin_attempt(
        account_id=account_id, command=_command(manifest, None)
    )
    with pytest.raises(CatalogServiceError) as raised:
        service.persist_or_reuse_snapshot(
            account_id=account_id, attempt_id=attempt_id, manifest=manifest
        )
    assert raised.value.code is CatalogErrorCode.UPLOAD_NOT_CONFIRMED

    service.finish_attempt(
        account_id=account_id, attempt_id=attempt_id,
        outcome=CaptureOutcome.FAILED, snapshot_id=None,
        failure_code=CatalogErrorCode.UPLOAD_NOT_CONFIRMED.value,
    )
    with pytest.raises(CatalogServiceError) as raised:
        service.finish_attempt(
            account_id=account_id, attempt_id=attempt_id,
            outcome=CaptureOutcome.FAILED, snapshot_id=None,
            failure_code=CatalogErrorCode.UPLOAD_NOT_CONFIRMED.value,
        )
    assert raised.value.code is CatalogErrorCode.VERSION_CONFLICT


@pytest.mark.parametrize("item_status", [UploadItemStatus.UPLOADED, UploadItemStatus.PENDING])
def test_unconfirmed_upload_item_is_rejected(
    catalog_database: tuple[sessionmaker[Session], UUID], item_status: UploadItemStatus
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    batch = _confirmed_batch(factory, account_id, object_suffix=item_status.value)
    with factory.begin() as session:
        item = session.scalar(select(UploadItem).where(UploadItem.batch_id == batch.id))
        assert item is not None
        item.status = item_status
    service = CatalogSnapshotService(factory)
    attempt_id = service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )
    with pytest.raises(CatalogServiceError) as raised:
        service.persist_or_reuse_snapshot(
            account_id=account_id, attempt_id=attempt_id, manifest=manifest
        )
    assert raised.value.code is CatalogErrorCode.UPLOAD_NOT_CONFIRMED


def test_unconfirmed_batch_and_manifest_item_mismatch_are_rejected(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    batch = _confirmed_batch(factory, account_id, object_suffix="batch-state")
    with factory.begin() as session:
        stored = session.get(UploadBatch, batch.id)
        assert stored is not None
        stored.status = UploadBatchStatus.READY_TO_CONFIRM
    service = CatalogSnapshotService(factory)
    attempt_id = service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )
    with pytest.raises(CatalogServiceError) as raised:
        service.persist_or_reuse_snapshot(
            account_id=account_id, attempt_id=attempt_id, manifest=manifest
        )
    assert raised.value.code is CatalogErrorCode.UPLOAD_NOT_CONFIRMED

    mismatch_manifest = deepcopy(manifest)
    assets = mismatch_manifest["assets"]
    assert isinstance(assets, list) and isinstance(assets[0], dict)
    assets[0]["filename"] = "different.jpg"
    mismatch_batch = _confirmed_batch(factory, account_id, object_suffix="mismatch")
    mismatch_attempt = service.begin_attempt(
        account_id=account_id,
        command=_command(mismatch_manifest, mismatch_batch.id),
    )
    with pytest.raises(CatalogServiceError) as raised:
        service.persist_or_reuse_snapshot(
            account_id=account_id,
            attempt_id=mismatch_attempt,
            manifest=mismatch_manifest,
        )
    assert raised.value.code is CatalogErrorCode.CONTRACT_INVALID


def test_attribute_identity_is_exact_and_marked_for_review(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest(supplier_sku_id=None)
    batch = _confirmed_batch(factory, account_id, object_suffix="attribute")
    service = CatalogSnapshotService(factory)
    attempt_id = service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )
    service.persist_or_reuse_snapshot(
        account_id=account_id, attempt_id=attempt_id, manifest=manifest
    )

    with factory() as session:
        sku = session.scalar(select(Sku))
        assert sku is not None
        assert sku.identity_kind is SkuIdentityKind.ATTRIBUTE_DIGEST
        assert sku.identity_needs_review is True
        assert sku.lifecycle_status is SkuLifecycleStatus.REVIEW_REQUIRED


def test_existing_draft_digest_is_never_reused(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    canonical = canonicalize_manifest(manifest)
    batch = _confirmed_batch(factory, account_id, object_suffix="draft")
    service = CatalogSnapshotService(factory)
    attempt_id = service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )
    with factory.begin() as session:
        attempt = session.get(CaptureAttempt, attempt_id)
        source = session.scalar(
            select(SourceProduct).where(SourceProduct.account_id == account_id)
        )
        assert attempt is not None and source is not None
        session.add(
            CaptureSnapshot(
                id=batch.snapshot_id, account_id=account_id, source_product_id=source.id,
                schema_version="1.1", semantic_digest=canonical.semantic_digest,
                manifest_json=canonical.persisted, status=SnapshotStatus.DRAFT,
                first_captured_at=attempt.captured_at,
            )
        )
    with pytest.raises(CatalogServiceError) as raised:
        service.persist_or_reuse_snapshot(
            account_id=account_id, attempt_id=attempt_id, manifest=manifest
        )
    assert raised.value.code is CatalogErrorCode.SEMANTIC_DIGEST_CONFLICT


def test_unexpected_child_integrity_failure_rolls_back_new_snapshot_graph(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    batch = _confirmed_batch(factory, account_id, object_suffix="rollback")
    service = CatalogSnapshotService(factory)
    attempt_id = service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )
    with factory.begin() as session:
        item = session.scalar(select(UploadItem).where(UploadItem.batch_id == batch.id))
        assert item is not None
        session.add(
            Asset(
                id=uuid4(), account_id=account_id, snapshot_id=uuid4(),
                upload_item_id=item.id, client_id="preexisting", kind="product_image",
                object_key="object/preexisting", sha256_hex="f" * 64,
                content_type="image/jpeg", byte_size=1,
            )
        )
    with pytest.raises(IntegrityError):
        service.persist_or_reuse_snapshot(
            account_id=account_id, attempt_id=attempt_id, manifest=manifest
        )
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(CaptureSnapshot)) == 0
        assert session.scalar(select(func.count()).select_from(SnapshotSku)) == 0
        assert session.scalar(select(func.count()).select_from(SnapshotSkuAsset)) == 0
        attempt = session.get(CaptureAttempt, attempt_id)
        assert attempt is not None and attempt.outcome is CaptureOutcome.PENDING
