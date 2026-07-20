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
from app.modules.audit.service import AuditService
from app.modules.catalog.canonicalization import canonicalize_manifest
from app.modules.catalog import service as catalog_service_module
from app.modules.catalog.models import (
    Asset,
    CaptureAttempt,
    CaptureSnapshot,
    SnapshotSku,
    Sku,
    SkuIdentityCandidate,
    SourceProduct,
)
from app.modules.catalog.repository import CatalogRepository
from app.modules.catalog.service import (
    AppendCorrection,
    BeginCapture,
    CatalogServiceError,
    CatalogCorrectionService,
    CatalogSnapshotService,
    SnapshotResult,
)
from app.modules.catalog.types import (
    CatalogErrorCode,
    CaptureOutcome,
    CorrectionDecisionType,
    SkuLifecycleStatus,
    SnapshotStatus,
)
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
        source_product_ids = set(
            session.scalars(
                select(CaptureAttempt.source_product_id).where(
                    CaptureAttempt.id.in_(attempt_ids),
                    CaptureAttempt.account_id == account_id,
                )
            )
        )
        assert len(source_product_ids) == 1
        source_product_id = next(iter(source_product_ids))
        assert session.scalar(
            select(func.count()).select_from(Sku).where(
                Sku.account_id == account_id,
                Sku.source_product_id == source_product_id,
            )
        ) == 0
        assert session.scalar(
            select(func.count()).select_from(SourceProduct).where(
                SourceProduct.account_id == account_id,
                SourceProduct.id == source_product_id,
            )
        ) == 1


def test_concurrent_lifecycle_compare_and_swap_has_one_winner(
    postgresql_factory: sessionmaker[Session],
) -> None:
    factory = postgresql_factory
    account_id = _account(factory)
    manifest = _manifest(title="cas")
    batch = _batch(factory, account_id, manifest)
    service = CatalogSnapshotService(factory)
    attempt = service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )
    service.persist_or_reuse_snapshot(
        account_id=account_id, attempt_id=attempt, manifest=manifest
    )
    with factory() as session:
        sku = session.scalar(select(Sku).where(Sku.account_id == account_id))
        assert sku is not None
        sku_id, source_product_id, expected_version = (
            sku.id,
            sku.source_product_id,
            sku.row_version,
        )

    barrier = Barrier(2)

    def update_lifecycle() -> CatalogErrorCode | None:
        try:
            with factory.begin() as session:
                barrier.wait(timeout=5)
                CatalogRepository(session).update_sku_lifecycle(
                    account_id=account_id,
                    source_product_id=source_product_id,
                    sku_id=sku_id,
                    expected_row_version=expected_version,
                    new_status=SkuLifecycleStatus.MISSING_LATEST,
                    last_seen_snapshot_id=None,
                )
        except CatalogServiceError as error:
            return error.code
        return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = [future.result(timeout=20) for future in [
            executor.submit(update_lifecycle), executor.submit(update_lifecycle)
        ]]

    assert sorted(outcome is None for outcome in outcomes) == [False, True]
    assert CatalogErrorCode.VERSION_CONFLICT in outcomes
    with factory() as session:
        stored = session.get(Sku, sku_id)
        assert stored is not None and stored.row_version == expected_version + 1


def test_concurrent_changed_supplier_id_converges_to_one_stable_sku(
    postgresql_factory: sessionmaker[Session],
) -> None:
    factory = postgresql_factory
    account_id = _account(factory)
    original = _manifest(title="original", sha256="3" * 64)
    original_batch = _batch(factory, account_id, original)
    service = CatalogSnapshotService(factory)
    original_attempt = service.begin_attempt(
        account_id=account_id, command=_command(original, original_batch.id)
    )
    service.persist_or_reuse_snapshot(
        account_id=account_id, attempt_id=original_attempt, manifest=original
    )

    manifests = [
        _manifest(title=f"changed-{number}", sha256=str(number) * 64)
        for number in (4, 5)
    ]
    for manifest in manifests:
        skus = manifest["skus"]
        assert isinstance(skus, list) and isinstance(skus[0], dict)
        skus[0]["supplier_sku_id"] = "sku-changed"
    batches = [_batch(factory, account_id, manifest) for manifest in manifests]
    attempts = [
        service.begin_attempt(account_id=account_id, command=_command(manifest, batch.id))
        for manifest, batch in zip(manifests, batches, strict=True)
    ]
    barrier = Barrier(2)

    def persist(index: int) -> SnapshotResult:
        barrier.wait(timeout=5)
        return CatalogSnapshotService(factory).persist_or_reuse_snapshot(
            account_id=account_id,
            attempt_id=attempts[index],
            manifest=manifests[index],
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [future.result(timeout=20) for future in [
            executor.submit(persist, 0), executor.submit(persist, 1)
        ]]

    assert len({result.snapshot_id for result in results}) == 2
    with factory() as session:
        changed = list(
            session.scalars(
                select(Sku).where(
                    Sku.account_id == account_id,
                    Sku.supplier_sku_id == "sku-changed",
                )
            )
        )
        assert len(changed) == 1
        candidates = list(
            session.scalars(
                select(SkuIdentityCandidate).where(
                    SkuIdentityCandidate.account_id == account_id,
                    SkuIdentityCandidate.source_product_id == changed[0].source_product_id,
                    SkuIdentityCandidate.candidate_sku_id == changed[0].id
                )
            )
        )
        assert 1 <= len(candidates) <= 2


def test_concurrent_duplicate_revoke_has_one_winner(
    postgresql_factory: sessionmaker[Session],
) -> None:
    factory = postgresql_factory
    account_id = _account(factory)
    manifest = _manifest(title="correction", sha256="6" * 64)
    batch = _batch(factory, account_id, manifest)
    snapshot_service = CatalogSnapshotService(factory)
    attempt = snapshot_service.begin_attempt(
        account_id=account_id, command=_command(manifest, batch.id)
    )
    result = snapshot_service.persist_or_reuse_snapshot(
        account_id=account_id, attempt_id=attempt, manifest=manifest
    )
    with factory() as session:
        snapshot_sku = session.scalar(
            select(SnapshotSku).where(
                SnapshotSku.account_id == account_id,
                SnapshotSku.snapshot_id == result.snapshot_id,
            )
        )
        asset = session.scalar(
            select(Asset).where(
                Asset.account_id == account_id,
                Asset.snapshot_id == result.snapshot_id,
            )
        )
        assert snapshot_sku is not None and asset is not None
        source_product_id = snapshot_sku.source_product_id
        sku_id = snapshot_sku.sku_id
        asset_id = asset.id

    correction_service = CatalogCorrectionService(factory, audit_service=AuditService())
    original = correction_service.append(
        account_id=account_id,
        actor_account_id=account_id,
        request_id=str(uuid4()),
        command=AppendCorrection(
            source_product_id=source_product_id,
            snapshot_id=result.snapshot_id,
            decision_type=CorrectionDecisionType.ASSET_INCLUDE,
            sku_id=sku_id,
            asset_id=asset_id,
            related_sku_id=None,
            payload={},
            reason="include",
            supersedes_id=None,
        ),
    )
    barrier = Barrier(2)

    def revoke() -> CatalogErrorCode | None:
        try:
            barrier.wait(timeout=5)
            CatalogCorrectionService(factory, audit_service=AuditService()).append(
                account_id=account_id,
                actor_account_id=account_id,
                request_id=str(uuid4()),
                command=AppendCorrection(
                    source_product_id=source_product_id,
                    snapshot_id=result.snapshot_id,
                    decision_type=CorrectionDecisionType.CORRECTION_REVOKE,
                    sku_id=None,
                    asset_id=None,
                    related_sku_id=None,
                    payload={},
                    reason="revoke",
                    supersedes_id=original.id,
                ),
            )
        except CatalogServiceError as error:
            return error.code
        return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = [future.result(timeout=20) for future in [
            executor.submit(revoke), executor.submit(revoke)
        ]]

    assert sorted(outcome is None for outcome in outcomes) == [False, True]
    assert CatalogErrorCode.VERSION_CONFLICT in outcomes


def test_concurrent_same_semantics_creates_one_confirmed_snapshot(
    postgresql_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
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
    with factory() as session:
        attempt = session.get(CaptureAttempt, attempts[0])
        assert attempt is not None
        source_product_id = attempt.source_product_id
    first_read_barrier = Barrier(2)
    original_snapshot_read = CatalogRepository.snapshot_by_semantic_digest
    original_constraint_name = catalog_service_module._constraint_name
    handled_constraints: list[str] = []

    def synchronized_snapshot_read(
        repository: CatalogRepository,
        *,
        account_id: UUID,
        source_product_id: UUID,
        semantic_digest: str,
    ) -> CaptureSnapshot | None:
        result = original_snapshot_read(
            repository,
            account_id=account_id,
            source_product_id=source_product_id,
            semantic_digest=semantic_digest,
        )
        if result is None:
            first_read_barrier.wait(timeout=5)
        return result

    def observed_constraint_name(error: object) -> str | None:
        name = original_constraint_name(error)  # type: ignore[arg-type]
        if name is not None:
            handled_constraints.append(name)
        return name

    monkeypatch.setattr(
        CatalogRepository, "snapshot_by_semantic_digest", synchronized_snapshot_read
    )
    monkeypatch.setattr(catalog_service_module, "_constraint_name", observed_constraint_name)

    def persist(attempt_id: UUID) -> SnapshotResult:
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
    assert "uq_capture_snapshots_source_digest" in handled_constraints
    for attempt_id, result in zip(attempts, results, strict=True):
        service.finish_attempt(
            account_id=account_id, attempt_id=attempt_id,
            outcome=(CaptureOutcome.REUSED_SNAPSHOT if result.reused else CaptureOutcome.CREATED_SNAPSHOT),
            snapshot_id=result.snapshot_id, failure_code=None,
        )
    with factory() as session:
        snapshot_id = results[0].snapshot_id
        assert session.scalar(
            select(func.count()).select_from(CaptureSnapshot).where(
                CaptureSnapshot.account_id == account_id,
                CaptureSnapshot.source_product_id == source_product_id,
            )
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(Asset).where(
                Asset.account_id == account_id,
                Asset.snapshot_id == snapshot_id,
            )
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(SnapshotSku).where(
                SnapshotSku.account_id == account_id,
                SnapshotSku.source_product_id == source_product_id,
                SnapshotSku.snapshot_id == snapshot_id,
            )
        ) == 1


def test_concurrent_changed_supplier_same_snapshot_creates_one_candidate_pair(
    postgresql_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = postgresql_factory
    account_id = _account(factory)
    service = CatalogSnapshotService(factory)

    seed_manifest = _manifest(title="seed", sha256="7" * 64)
    seed_skus = seed_manifest["skus"]
    assert isinstance(seed_skus, list) and isinstance(seed_skus[0], dict)
    seed_skus[0]["supplier_sku_id"] = "sku-old"
    seed_batch = _batch(factory, account_id, seed_manifest)
    seed_attempt = service.begin_attempt(
        account_id=account_id, command=_command(seed_manifest, seed_batch.id)
    )
    seed_result = service.persist_or_reuse_snapshot(
        account_id=account_id, attempt_id=seed_attempt, manifest=seed_manifest
    )

    changed_manifest = _manifest(title="changed", sha256="8" * 64)
    changed_skus = changed_manifest["skus"]
    assert isinstance(changed_skus, list) and isinstance(changed_skus[0], dict)
    changed_skus[0]["supplier_sku_id"] = "sku-new"
    batches = [_batch(factory, account_id, changed_manifest) for _ in range(2)]
    attempts = [
        service.begin_attempt(
            account_id=account_id,
            command=_command(changed_manifest, batch.id),
        )
        for batch in batches
    ]
    with factory() as session:
        seed_snapshot = session.get(CaptureSnapshot, seed_result.snapshot_id)
        assert seed_snapshot is not None
        old_sku = session.scalar(
            select(Sku).where(
                Sku.account_id == account_id,
                Sku.source_product_id == seed_snapshot.source_product_id,
                Sku.supplier_sku_id == "sku-old",
            )
        )
        assert old_sku is not None
        source_product_id = seed_snapshot.source_product_id
        old_sku_id = old_sku.id

    first_read_barrier = Barrier(2)
    original_snapshot_read = CatalogRepository.snapshot_by_semantic_digest

    def synchronized_snapshot_read(
        repository: CatalogRepository,
        *,
        account_id: UUID,
        source_product_id: UUID,
        semantic_digest: str,
    ) -> CaptureSnapshot | None:
        result = original_snapshot_read(
            repository,
            account_id=account_id,
            source_product_id=source_product_id,
            semantic_digest=semantic_digest,
        )
        if result is None:
            first_read_barrier.wait(timeout=5)
        return result

    monkeypatch.setattr(
        CatalogRepository, "snapshot_by_semantic_digest", synchronized_snapshot_read
    )

    def persist(attempt_id: UUID) -> SnapshotResult:
        return CatalogSnapshotService(factory).persist_or_reuse_snapshot(
            account_id=account_id,
            attempt_id=attempt_id,
            manifest=changed_manifest,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [
            future.result(timeout=20)
            for future in [executor.submit(persist, attempt_id) for attempt_id in attempts]
        ]

    assert len({result.snapshot_id for result in results}) == 1
    assert sorted(result.reused for result in results) == [False, True]
    snapshot_id = results[0].snapshot_id
    with factory() as session:
        snapshot = session.get(CaptureSnapshot, snapshot_id)
        new_sku = session.scalar(
            select(Sku).where(
                Sku.account_id == account_id,
                Sku.source_product_id == source_product_id,
                Sku.supplier_sku_id == "sku-new",
            )
        )
        assert snapshot is not None and snapshot.status is SnapshotStatus.CONFIRMED
        assert new_sku is not None
        candidates = list(
            session.scalars(
                select(SkuIdentityCandidate).where(
                    SkuIdentityCandidate.account_id == account_id,
                    SkuIdentityCandidate.source_product_id == source_product_id,
                    SkuIdentityCandidate.snapshot_id == snapshot_id,
                    SkuIdentityCandidate.candidate_sku_id == new_sku.id,
                    SkuIdentityCandidate.existing_sku_id == old_sku_id,
                )
            )
        )
        assert len(candidates) == 1


def test_concurrent_different_snapshots_reuse_one_supplier_sku(
    postgresql_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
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
    with factory() as session:
        attempt = session.get(CaptureAttempt, attempts[0])
        assert attempt is not None
        source_product_id = attempt.source_product_id
    first_read_barrier = Barrier(2)
    original_sku_read = CatalogRepository.sku_by_supplier_id
    original_constraint_name = catalog_service_module._constraint_name
    handled_constraints: list[str] = []

    def synchronized_sku_read(
        repository: CatalogRepository,
        *,
        account_id: UUID,
        source_product_id: UUID,
        supplier_sku_id: str,
        for_update: bool = False,
    ) -> Sku | None:
        result = original_sku_read(
            repository,
            account_id=account_id,
            source_product_id=source_product_id,
            supplier_sku_id=supplier_sku_id,
            for_update=for_update,
        )
        if result is None:
            first_read_barrier.wait(timeout=5)
        return result

    def observed_constraint_name(error: object) -> str | None:
        name = original_constraint_name(error)  # type: ignore[arg-type]
        if name is not None:
            handled_constraints.append(name)
        return name

    monkeypatch.setattr(CatalogRepository, "sku_by_supplier_id", synchronized_sku_read)
    monkeypatch.setattr(catalog_service_module, "_constraint_name", observed_constraint_name)

    def persist(index: int) -> SnapshotResult:
        return CatalogSnapshotService(factory).persist_or_reuse_snapshot(
            account_id=account_id, attempt_id=attempts[index], manifest=manifests[index]
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        [future.result(timeout=20) for future in [executor.submit(persist, index) for index in range(2)]]
    with factory() as session:
        assert session.scalar(
            select(func.count()).select_from(CaptureSnapshot).where(
                CaptureSnapshot.account_id == account_id,
                CaptureSnapshot.source_product_id == source_product_id,
            )
        ) == 2
        assert session.scalar(
            select(func.count()).select_from(Sku).where(
                Sku.account_id == account_id,
                Sku.source_product_id == source_product_id,
            )
        ) == 1
    assert "ux_skus_account_source_supplier" in handled_constraints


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
        assert session.scalar(
            select(func.count()).select_from(CaptureSnapshot).where(
                CaptureSnapshot.account_id == account_id,
                CaptureSnapshot.source_product_id == attempt.source_product_id,
            )
        ) == 0
        assert session.scalar(
            select(func.count()).select_from(Asset).where(
                Asset.account_id == account_id,
                Asset.snapshot_id == batch.snapshot_id,
            )
        ) == 0
        assert session.scalar(
            select(func.count()).select_from(SnapshotSku).where(
                SnapshotSku.account_id == account_id,
                SnapshotSku.source_product_id == attempt.source_product_id,
                SnapshotSku.snapshot_id == batch.snapshot_id,
            )
        ) == 0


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


@pytest.mark.parametrize("mismatch", ["batch_has_extra", "manifest_has_extra"])
def test_postgresql_rejects_missing_or_extra_manifest_asset(
    postgresql_factory: sessionmaker[Session], mismatch: str
) -> None:
    factory = postgresql_factory
    account_id = _account(factory)
    manifest = _manifest()
    batch = _batch(factory, account_id, manifest)

    if mismatch == "batch_has_extra":
        with factory.begin() as session:
            stored_batch = session.get(UploadBatch, batch.id)
            assert stored_batch is not None
            stored_batch.item_count = 2
            stored_batch.total_byte_size = 2
            session.add(
                UploadItem(
                    id=uuid4(), batch_id=batch.id, client_id="image-extra",
                    object_key=f"object/{uuid4()}", original_filename="extra.jpg",
                    content_type="image/jpeg", byte_size=1, sha256_hex="e" * 64,
                    checksum_sha256_base64="x" * 44,
                    status=UploadItemStatus.CONFIRMED,
                    confirmed_at=datetime.now(UTC),
                )
            )
    else:
        assets = manifest["assets"]
        assert isinstance(assets, list)
        assets.append(
            {
                "client_id": "image-extra", "kind": "product_image",
                "filename": "extra.jpg", "sha256": "e" * 64,
                "content_type": "image/jpeg", "byte_size": 1,
            }
        )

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
        assert attempt is not None
        assert session.scalar(
            select(func.count()).select_from(CaptureSnapshot).where(
                CaptureSnapshot.account_id == account_id,
                CaptureSnapshot.source_product_id == attempt.source_product_id,
                CaptureSnapshot.id == batch.snapshot_id,
            )
        ) == 0
