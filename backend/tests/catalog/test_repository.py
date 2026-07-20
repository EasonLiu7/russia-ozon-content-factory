from __future__ import annotations

from datetime import UTC, datetime, timedelta
from inspect import signature
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.catalog.models import CaptureAttempt, SourceProduct
from app.modules.catalog.repository import CatalogRepository
from app.modules.catalog.types import CaptureOutcome
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)


PUBLIC_LOOKUPS = {
    "source_product_by_identity",
    "source_product_by_id",
    "attempt_by_id",
    "snapshot_by_semantic_digest",
    "upload_batch_by_id",
    "confirmed_upload_items",
    "sku_by_supplier_id",
    "sku_by_attribute_digest",
}


def test_repository_public_lookups_require_explicit_account_scope() -> None:
    for method_name in PUBLIC_LOOKUPS:
        parameters = signature(getattr(CatalogRepository, method_name)).parameters
        assert "account_id" in parameters


def test_repository_hides_cross_account_rows_and_returns_only_confirmed_uploads() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    try:
        with Session(engine, expire_on_commit=False) as session:
            owner = Account(
                id=uuid4(), email_normalized="catalog-owner@example.test", password_hash="hash"
            )
            outsider = Account(
                id=uuid4(), email_normalized="catalog-outsider@example.test", password_hash="hash"
            )
            source = SourceProduct(
                account_id=owner.id,
                source_platform="1688",
                supplier_product_id="123456",
                canonical_product_url="https://detail.1688.com/offer/123456.html",
            )
            batch = UploadBatch(
                id=uuid4(),
                snapshot_id=uuid4(),
                account_id=owner.id,
                source_platform="1688",
                supplier_product_id="123456",
                idempotency_key="repo-test",
                request_digest="a" * 64,
                status=UploadBatchStatus.CONFIRMED,
                item_count=1,
                total_byte_size=1,
                cleanup_after=now + timedelta(days=1),
                confirmed_at=now,
            )
            batch.items = [
                UploadItem(
                    id=uuid4(), client_id="image-1", object_key="object/repo-1",
                    original_filename="one.jpg", content_type="image/jpeg", byte_size=1,
                    sha256_hex="b" * 64, checksum_sha256_base64="x" * 44,
                    status=UploadItemStatus.CONFIRMED, confirmed_at=now,
                )
            ]
            session.add_all([owner, outsider, source, batch])
            session.flush()
            attempt = CaptureAttempt(
                account_id=owner.id,
                source_product_id=source.id,
                upload_batch_id=batch.id,
                captured_at=now,
                collector_version="collector-1",
                submitted_manifest_digest="c" * 64,
                outcome=CaptureOutcome.PENDING,
            )
            session.add(attempt)
            session.commit()

            repository = CatalogRepository(session)
            assert repository.source_product_by_identity(
                account_id=owner.id,
                source_platform="1688",
                supplier_product_id="123456",
            ) is source
            assert repository.source_product_by_id(
                account_id=outsider.id, source_product_id=source.id
            ) is None
            assert repository.attempt_by_id(
                account_id=outsider.id, attempt_id=attempt.id
            ) is None
            confirmed = repository.confirmed_upload_items(
                account_id=owner.id, upload_batch_id=batch.id
            )
            assert confirmed is not None
            assert [item.client_id for item in confirmed[1]] == ["image-1"]
            assert repository.confirmed_upload_items(
                account_id=outsider.id, upload_batch_id=batch.id
            ) is None

            batch.items[0].status = UploadItemStatus.UPLOADED
            session.commit()
            assert repository.confirmed_upload_items(
                account_id=owner.id, upload_batch_id=batch.id
            ) is None
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
