from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.modules.accounts.models import Account
from app.modules.catalog.canonicalization import canonicalize_manifest
from app.modules.catalog.models import Asset, CaptureAttempt, CaptureSnapshot, SnapshotSku, Sku
from app.modules.catalog.service import (
    BeginCapture,
    CatalogServiceError,
    CatalogSnapshotService,
    SnapshotResult,
)
from app.modules.catalog.types import CatalogErrorCode, CaptureOutcome, SnapshotStatus
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)


_TEST_DATABASE_NAME = re.compile(r"(?:test|verify)", re.IGNORECASE)


@pytest.fixture(scope="module")
def postgresql_factory() -> sessionmaker[Session]:
    database_url = os.environ.get("MIGRATION_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("Catalog PostgreSQL tests require MIGRATION_TEST_DATABASE_URL")
    parsed = make_url(database_url)
    if (
        not parsed.drivername.startswith("postgresql")
        or parsed.database is None
        or _TEST_DATABASE_NAME.search(parsed.database) is None
    ):
        raise ValueError(
            "MIGRATION_TEST_DATABASE_URL must target a dedicated PostgreSQL test/verify database"
        )
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine(database_url, isolation_level="READ COMMITTED")
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()
        command.downgrade(config, "base")


def _account(factory: sessionmaker[Session]) -> UUID:
    account_id = uuid4()
    with factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"catalog-pg-{account_id}@example.test",
                password_hash="test-only-hash",
            )
        )
    return account_id


def _manifest(*, title: str = "测试商品", sha256: str = "a" * 64) -> dict[str, object]:
    return {
        "schema_version": "1.1",
        "source": {
            "platform": "1688",
            "product_url": "https://detail.1688.com/offer/123456.html",
            "supplier_product_id": "123456",
            "captured_at": "2026-07-20T00:00:00Z",
        },
        "product": {"title_zh": title},
        "skus": [
            {
                "supplier_sku_id": "sku-shared",
                "attributes": [{"name_zh": "颜色", "value_zh": "红色"}],
                "asset_client_ids": ["image-1"],
            }
        ],
        "assets": [
            {
                "client_id": "image-1", "kind": "sku_image", "filename": "one.jpg",
                "sha256": sha256, "content_type": "image/jpeg", "byte_size": 1,
            }
        ],
    }


def _batch(
    factory: sessionmaker[Session], account_id: UUID, manifest: dict[str, object]
) -> UploadBatch:
    assets = manifest["assets"]
    assert isinstance(assets, list) and isinstance(assets[0], dict)
    sha256 = str(assets[0]["sha256"])
    now = datetime.now(UTC)
    batch = UploadBatch(
        id=uuid4(), snapshot_id=uuid4(), account_id=account_id,
        source_platform="1688", supplier_product_id="123456",
        idempotency_key=str(uuid4()), request_digest=sha256,
        status=UploadBatchStatus.CONFIRMED, item_count=1, total_byte_size=1,
        cleanup_after=now + timedelta(days=1), confirmed_at=now,
    )
    batch.items = [
        UploadItem(
            id=uuid4(), client_id="image-1", object_key=f"object/{uuid4()}",
            original_filename="one.jpg", content_type="image/jpeg", byte_size=1,
            sha256_hex=sha256, checksum_sha256_base64="x" * 44,
            status=UploadItemStatus.CONFIRMED, confirmed_at=now,
        )
    ]
    with factory.begin() as session:
        session.add(batch)
    return batch


def _command(manifest: dict[str, object], batch_id: UUID | None) -> BeginCapture:
    return BeginCapture(
        source_platform="1688", supplier_product_id="123456",
        canonical_product_url="https://detail.1688.com/offer/123456.html",
        captured_at=datetime.now(UTC), collector_version="collector-pg",
        submitted_manifest_digest=canonicalize_manifest(manifest).semantic_digest,
        upload_batch_id=batch_id,
    )


def test_concurrent_begin_creates_one_source_product(
    postgresql_factory: sessionmaker[Session],
) -> None:
    factory = postgresql_factory
    account_id = _account(factory)
    manifest = _manifest()
    barrier = Barrier(2)

    def begin() -> UUID:
        barrier.wait()
        return CatalogSnapshotService(factory).begin_attempt(
            account_id=account_id, command=_command(manifest, None)
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        attempt_ids = [future.result(timeout=20) for future in [executor.submit(begin) for _ in range(2)]]
    assert len(set(attempt_ids)) == 2
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Sku)) == 0
        from app.modules.catalog.models import SourceProduct
        assert session.scalar(select(func.count()).select_from(SourceProduct)) == 1


def test_concurrent_same_semantics_creates_one_confirmed_snapshot(
    postgresql_factory: sessionmaker[Session],
) -> None:
    factory = postgresql_factory
    account_id = _account(factory)
    manifest = _manifest()
    batches = [_batch(factory, account_id, manifest) for _ in range(2)]
    service = CatalogSnapshotService(factory)
    attempts = [
        service.begin_attempt(account_id=account_id, command=_command(manifest, batch.id))
        for batch in batches
    ]
    barrier = Barrier(2)

    def persist(attempt_id: UUID) -> SnapshotResult:
        barrier.wait()
        return CatalogSnapshotService(factory).persist_or_reuse_snapshot(
            account_id=account_id, attempt_id=attempt_id, manifest=manifest
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [
            future.result(timeout=20)
            for future in [executor.submit(persist, attempt_id) for attempt_id in attempts]
        ]
    assert len({result.snapshot_id for result in results}) == 1
    assert sorted(result.reused for result in results) == [False, True]
    for attempt_id, result in zip(attempts, results, strict=True):
        service.finish_attempt(
            account_id=account_id, attempt_id=attempt_id,
            outcome=(CaptureOutcome.REUSED_SNAPSHOT if result.reused else CaptureOutcome.CREATED_SNAPSHOT),
            snapshot_id=result.snapshot_id, failure_code=None,
        )
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(CaptureSnapshot)) == 1
        assert session.scalar(select(func.count()).select_from(Asset)) == 1
        assert session.scalar(select(func.count()).select_from(SnapshotSku)) == 1


def test_concurrent_different_snapshots_reuse_one_supplier_sku(
    postgresql_factory: sessionmaker[Session],
) -> None:
    factory = postgresql_factory
    account_id = _account(factory)
    manifests = [_manifest(title="商品一", sha256="1" * 64), _manifest(title="商品二", sha256="2" * 64)]
    batches = [_batch(factory, account_id, manifest) for manifest in manifests]
    service = CatalogSnapshotService(factory)
    attempts = [
        service.begin_attempt(account_id=account_id, command=_command(manifest, batch.id))
        for manifest, batch in zip(manifests, batches, strict=True)
    ]
    barrier = Barrier(2)

    def persist(index: int) -> SnapshotResult:
        barrier.wait()
        return CatalogSnapshotService(factory).persist_or_reuse_snapshot(
            account_id=account_id, attempt_id=attempts[index], manifest=manifests[index]
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        [future.result(timeout=20) for future in [executor.submit(persist, index) for index in range(2)]]
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(CaptureSnapshot)) == 2
        assert session.scalar(select(func.count()).select_from(Sku)) == 1


def test_postgresql_mid_graph_failure_rolls_back_all_new_children(
    postgresql_factory: sessionmaker[Session],
) -> None:
    factory = postgresql_factory
    account_id = _account(factory)
    manifest = _manifest()
    skus = manifest["skus"]
    assert isinstance(skus, list) and isinstance(skus[0], dict)
    skus.append(dict(skus[0]))
    batch = _batch(factory, account_id, manifest)
    service = CatalogSnapshotService(factory)
    attempt_id = service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )

    with pytest.raises(CatalogServiceError) as raised:
        service.persist_or_reuse_snapshot(
            account_id=account_id, attempt_id=attempt_id, manifest=manifest
        )
    assert raised.value.code is CatalogErrorCode.CONTRACT_INVALID
    with factory() as session:
        attempt = session.get(CaptureAttempt, attempt_id)
        assert attempt is not None and attempt.outcome is CaptureOutcome.PENDING
        assert session.scalar(select(func.count()).select_from(CaptureSnapshot)) == 0
        assert session.scalar(select(func.count()).select_from(Asset)) == 0
        assert session.scalar(select(func.count()).select_from(SnapshotSku)) == 0


def test_postgresql_cross_account_unconfirmed_and_draft_conflicts_are_rejected(
    postgresql_factory: sessionmaker[Session],
) -> None:
    factory = postgresql_factory
    owner_id = _account(factory)
    outsider_id = _account(factory)
    manifest = _manifest()
    batch = _batch(factory, owner_id, manifest)
    service = CatalogSnapshotService(factory)
    with pytest.raises(CatalogServiceError) as raised:
        service.begin_attempt(
            account_id=outsider_id, command=_command(manifest, batch.id)
        )
    assert raised.value.code is CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH

    with factory.begin() as session:
        item = session.scalar(select(UploadItem).where(UploadItem.batch_id == batch.id))
        assert item is not None
        item.status = UploadItemStatus.UPLOADED
    attempt_id = service.begin_attempt(
        account_id=owner_id, command=_command(manifest, batch.id)
    )
    with pytest.raises(CatalogServiceError) as raised:
        service.persist_or_reuse_snapshot(
            account_id=owner_id, attempt_id=attempt_id, manifest=manifest
        )
    assert raised.value.code is CatalogErrorCode.UPLOAD_NOT_CONFIRMED

    with factory.begin() as session:
        item = session.scalar(select(UploadItem).where(UploadItem.batch_id == batch.id))
        attempt = session.get(CaptureAttempt, attempt_id)
        assert item is not None and attempt is not None
        item.status = UploadItemStatus.CONFIRMED
        session.add(
            CaptureSnapshot(
                id=batch.snapshot_id, account_id=owner_id,
                source_product_id=attempt.source_product_id, schema_version="1.1",
                semantic_digest=canonicalize_manifest(manifest).semantic_digest,
                manifest_json=canonicalize_manifest(manifest).persisted,
                status=SnapshotStatus.DRAFT, first_captured_at=attempt.captured_at,
            )
        )
    with pytest.raises(CatalogServiceError) as raised:
        service.persist_or_reuse_snapshot(
            account_id=owner_id, attempt_id=attempt_id, manifest=manifest
        )
    assert raised.value.code is CatalogErrorCode.SEMANTIC_DIGEST_CONFLICT
