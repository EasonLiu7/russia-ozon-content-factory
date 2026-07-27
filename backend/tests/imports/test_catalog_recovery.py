from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.catalog.canonicalization import canonicalize_manifest
from app.modules.catalog.models import CaptureAttempt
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
            object_key=f"object/recovery/{batch.id}",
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


def _add_account(factory: sessionmaker[Session]) -> UUID:
    account_id = uuid4()
    with factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"recovery-{account_id}@example.test",
                password_hash="test-only-hash",
            )
        )
    return account_id


def _completed_success(
    factory: sessionmaker[Session], account_id: UUID
) -> tuple[CatalogSnapshotService, UUID, UUID]:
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
    return catalog_service, attempt_id, result.snapshot_id


def _completed_failure(
    factory: sessionmaker[Session], account_id: UUID
) -> tuple[CatalogSnapshotService, UUID]:
    manifest = _manifest()
    batch = _confirmed_batch(factory, account_id)
    catalog_service = CatalogSnapshotService(factory)
    attempt_id = catalog_service.begin_attempt(
        account_id=account_id,
        command=_command(manifest, batch.id),
    )
    catalog_service.finish_attempt(
        account_id=account_id,
        attempt_id=attempt_id,
        outcome=CaptureOutcome.FAILED,
        snapshot_id=None,
        failure_code=CatalogErrorCode.CONTRACT_INVALID.value,
    )
    return catalog_service, attempt_id


def _assert_version_conflict(call: Callable[[], None]) -> None:
    with pytest.raises(CatalogServiceError) as error:
        call()
    assert error.value.code is CatalogErrorCode.VERSION_CONFLICT


def test_get_or_begin_attempt_persists_utc_and_reuses_same_instant(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    batch = _confirmed_batch(factory, account_id)
    catalog_service = CatalogSnapshotService(factory)
    utc_command = _command(manifest, batch.id)
    offset_command = BeginCapture(
        source_platform=utc_command.source_platform,
        supplier_product_id=utc_command.supplier_product_id,
        canonical_product_url=utc_command.canonical_product_url,
        captured_at=datetime(2026, 7, 20, 8, tzinfo=timezone(timedelta(hours=8))),
        collector_version=utc_command.collector_version,
        submitted_manifest_digest=utc_command.submitted_manifest_digest,
        upload_batch_id=utc_command.upload_batch_id,
    )

    first = catalog_service.get_or_begin_attempt(account_id=account_id, command=offset_command)
    second = catalog_service.get_or_begin_attempt(account_id=account_id, command=utc_command)

    assert second == first
    with factory() as session:
        attempt = session.scalar(select(CaptureAttempt).where(CaptureAttempt.id == first))
        assert attempt is not None
        assert attempt.captured_at.replace(tzinfo=UTC) == utc_command.captured_at

    with pytest.raises(CatalogServiceError) as error:
        catalog_service.get_or_begin_attempt(
            account_id=account_id,
            command=BeginCapture(
                source_platform=utc_command.source_platform,
                supplier_product_id=utc_command.supplier_product_id,
                canonical_product_url=utc_command.canonical_product_url,
                captured_at=utc_command.captured_at + timedelta(seconds=1),
                collector_version=utc_command.collector_version,
                submitted_manifest_digest=utc_command.submitted_manifest_digest,
                upload_batch_id=utc_command.upload_batch_id,
            ),
        )
    assert error.value.code is CatalogErrorCode.CONTRACT_INVALID


def test_idempotent_finish_accepts_identical_success_replay(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    catalog_service, attempt_id, snapshot_id = _completed_success(factory, account_id)

    catalog_service.finish_attempt_idempotently(
        account_id=account_id,
        attempt_id=attempt_id,
        outcome=CaptureOutcome.CREATED_SNAPSHOT,
        snapshot_id=snapshot_id,
        failure_code=None,
    )


def test_idempotent_finish_accepts_identical_failed_replay(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    catalog_service, attempt_id = _completed_failure(factory, account_id)

    catalog_service.finish_attempt_idempotently(
        account_id=account_id,
        attempt_id=attempt_id,
        outcome=CaptureOutcome.FAILED,
        snapshot_id=None,
        failure_code=CatalogErrorCode.CONTRACT_INVALID.value,
    )


def test_idempotent_finish_rejects_outcome_only_difference(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    catalog_service, attempt_id, snapshot_id = _completed_success(factory, account_id)

    _assert_version_conflict(
        lambda: catalog_service.finish_attempt_idempotently(
            account_id=account_id,
            attempt_id=attempt_id,
            outcome=CaptureOutcome.REUSED_SNAPSHOT,
            snapshot_id=snapshot_id,
            failure_code=None,
        )
    )


def test_idempotent_finish_rejects_snapshot_only_difference(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    catalog_service, attempt_id, _ = _completed_success(factory, account_id)

    _assert_version_conflict(
        lambda: catalog_service.finish_attempt_idempotently(
            account_id=account_id,
            attempt_id=attempt_id,
            outcome=CaptureOutcome.CREATED_SNAPSHOT,
            snapshot_id=uuid4(),
            failure_code=None,
        )
    )


def test_idempotent_finish_rejects_failure_code_only_difference(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    catalog_service, attempt_id = _completed_failure(factory, account_id)

    _assert_version_conflict(
        lambda: catalog_service.finish_attempt_idempotently(
            account_id=account_id,
            attempt_id=attempt_id,
            outcome=CaptureOutcome.FAILED,
            snapshot_id=None,
            failure_code=CatalogErrorCode.UPLOAD_NOT_CONFIRMED.value,
        )
    )


def test_idempotent_finish_rejects_success_failure_none_combinations(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    success_service, success_attempt_id, success_snapshot_id = _completed_success(factory, account_id)
    failure_service, failure_attempt_id = _completed_failure(factory, account_id)

    _assert_version_conflict(
        lambda: success_service.finish_attempt_idempotently(
            account_id=account_id,
            attempt_id=success_attempt_id,
            outcome=CaptureOutcome.CREATED_SNAPSHOT,
            snapshot_id=success_snapshot_id,
            failure_code=CatalogErrorCode.CONTRACT_INVALID.value,
        )
    )
    _assert_version_conflict(
        lambda: failure_service.finish_attempt_idempotently(
            account_id=account_id,
            attempt_id=failure_attempt_id,
            outcome=CaptureOutcome.FAILED,
            snapshot_id=None,
            failure_code=None,
        )
    )


def test_idempotent_finish_rejects_wrong_account(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    catalog_service, attempt_id, snapshot_id = _completed_success(factory, account_id)
    wrong_account_id = _add_account(factory)

    with pytest.raises(CatalogServiceError) as error:
        catalog_service.finish_attempt_idempotently(
            account_id=wrong_account_id,
            attempt_id=attempt_id,
            outcome=CaptureOutcome.CREATED_SNAPSHOT,
            snapshot_id=snapshot_id,
            failure_code=None,
        )
    assert error.value.code is CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH


def test_get_or_begin_attempt_rejects_product_identity_mismatch(
    catalog_database: tuple[sessionmaker[Session], UUID],
) -> None:
    factory, account_id = catalog_database
    manifest = _manifest()
    batch = _confirmed_batch(factory, account_id)
    catalog_service = CatalogSnapshotService(factory)
    command = _command(manifest, batch.id)
    catalog_service.get_or_begin_attempt(account_id=account_id, command=command)

    with pytest.raises(CatalogServiceError) as error:
        catalog_service.get_or_begin_attempt(
            account_id=account_id,
            command=BeginCapture(
                source_platform=command.source_platform,
                supplier_product_id="654321",
                canonical_product_url="https://detail.1688.com/offer/654321.html",
                captured_at=command.captured_at,
                collector_version=command.collector_version,
                submitted_manifest_digest=command.submitted_manifest_digest,
                upload_batch_id=command.upload_batch_id,
            ),
        )
    assert error.value.code is CatalogErrorCode.CONTRACT_INVALID
