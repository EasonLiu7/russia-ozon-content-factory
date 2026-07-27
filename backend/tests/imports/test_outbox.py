from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import BigInteger, Integer, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.imports.enums import ImportErrorCode, ImportJobStatus, OutboxStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob
from app.modules.imports.repository import ImportRepository
from app.modules.storage.models import UploadBatch, UploadBatchStatus


def test_outbox_attempt_count_uses_big_integer_mapping() -> None:
    outbox_column = ImportDispatchOutbox.__table__.c.attempt_count
    job_column = ImportJob.__table__.c.attempt_count

    assert isinstance(outbox_column.type, BigInteger)
    assert type(job_column.type) is Integer


def test_claim_due_dispatches_sets_a_fenced_lease() -> None:
    factory, dispatch_id = _factory_with_pending_dispatch()
    now = datetime.now(UTC)

    with factory.begin() as session:
        claimed = ImportRepository(session).claim_due_dispatches(
            now=now, lease_duration=timedelta(seconds=60), limit=5
        )
        assert [item.id for item in claimed] == [dispatch_id]
        assert claimed[0].status is OutboxStatus.CLAIMED
        assert claimed[0].claim_token is not None
        assert claimed[0].lease_until == now + timedelta(seconds=60)
        assert claimed[0].attempt_count == 1


def test_expired_lease_is_claimed_with_a_new_token_and_stale_claimant_is_fenced() -> None:
    factory, dispatch_id = _factory_with_pending_dispatch()
    first_now = datetime.now(UTC)
    with factory.begin() as session:
        first = ImportRepository(session).claim_due_dispatches(
            now=first_now, lease_duration=timedelta(seconds=1), limit=1
        )
        first_token = first[0].claim_token
        assert first_token is not None
        assert first[0].attempt_count == 1

    with factory.begin() as session:
        repository = ImportRepository(session)
        assert not repository.mark_dispatch_sent(
            dispatch_id=dispatch_id, claim_token=first_token, now=first_now + timedelta(seconds=2)
        )
        assert not repository.release_dispatch(
            dispatch_id=dispatch_id,
            claim_token=first_token,
            now=first_now + timedelta(seconds=2),
            error_code=ImportErrorCode.BROKER_TEMPORARILY_UNAVAILABLE,
        )

    with factory.begin() as session:
        second = ImportRepository(session).claim_due_dispatches(
            now=first_now + timedelta(seconds=2), lease_duration=timedelta(seconds=60), limit=1
        )
        second_token = second[0].claim_token
        assert second_token is not None
        assert second_token != first_token
        assert second[0].attempt_count == 2
        repository = ImportRepository(session)
        assert not repository.mark_dispatch_sent(
            dispatch_id=dispatch_id, claim_token=first_token, now=first_now + timedelta(seconds=2)
        )
        assert not repository.release_dispatch(
            dispatch_id=dispatch_id,
            claim_token=first_token,
            now=first_now + timedelta(seconds=2),
            error_code=ImportErrorCode.BROKER_TEMPORARILY_UNAVAILABLE,
        )
        assert repository.mark_dispatch_sent(
            dispatch_id=dispatch_id, claim_token=second_token, now=first_now + timedelta(seconds=2)
        )

    with factory() as session:
        dispatch = session.get(ImportDispatchOutbox, dispatch_id)
        assert dispatch is not None
        assert dispatch.status is OutboxStatus.SENT
        assert dispatch.claim_token is None
        assert dispatch.lease_until is None


def test_future_pending_and_unexpired_claimed_dispatches_are_not_claimed() -> None:
    factory, dispatch_id = _factory_with_pending_dispatch()
    now = datetime.now(UTC)
    with factory.begin() as session:
        dispatch = session.get(ImportDispatchOutbox, dispatch_id)
        assert dispatch is not None
        dispatch.next_attempt_at = now + timedelta(seconds=1)
        assert ImportRepository(session).claim_due_dispatches(
            now=now, lease_duration=timedelta(seconds=60), limit=1
        ) == []
        dispatch.status = OutboxStatus.CLAIMED
        dispatch.claim_token = uuid4()
        dispatch.lease_until = now + timedelta(seconds=60)
        assert ImportRepository(session).claim_due_dispatches(
            now=now, lease_duration=timedelta(seconds=60), limit=1
        ) == []


def test_release_requires_stable_error_code_and_respects_next_attempt_time() -> None:
    factory, dispatch_id = _factory_with_pending_dispatch()
    now = datetime.now(UTC)
    retry_at = now + timedelta(seconds=30)
    with factory.begin() as session:
        repository = ImportRepository(session)
        claimed = repository.claim_due_dispatches(
            now=now, lease_duration=timedelta(seconds=60), limit=1
        )
        token = claimed[0].claim_token
        assert token is not None
        assert repository.release_dispatch(
            dispatch_id=dispatch_id,
            claim_token=token,
            now=now,
            error_code=ImportErrorCode.BROKER_TEMPORARILY_UNAVAILABLE,
            next_attempt_at=retry_at,
        )
        dispatch = session.get(ImportDispatchOutbox, dispatch_id)
        assert dispatch is not None
        assert dispatch.status is OutboxStatus.PENDING
        assert dispatch.attempt_count == 1
        assert dispatch.claim_token is None
        assert dispatch.lease_until is None
        assert dispatch.next_attempt_at == retry_at
        assert dispatch.last_error_code == ImportErrorCode.BROKER_TEMPORARILY_UNAVAILABLE.value
        with pytest.raises(ValueError):
            repository.release_dispatch(
                dispatch_id=dispatch_id,
                claim_token=uuid4(),
                now=now,
                error_code="raw exception message",  # type: ignore[arg-type]
            )


def test_dispatch_can_be_reclaimed_after_the_third_broker_attempt() -> None:
    factory, dispatch_id = _factory_with_pending_dispatch()
    now = datetime.now(UTC)

    for expected_attempt_count in range(1, 6):
        with factory.begin() as session:
            repository = ImportRepository(session)
            claimed = repository.claim_due_dispatches(
                now=now,
                lease_duration=timedelta(seconds=60),
                limit=1,
            )
            assert [item.id for item in claimed] == [dispatch_id]
            assert claimed[0].attempt_count == expected_attempt_count
            token = claimed[0].claim_token
            assert token is not None
            assert repository.release_dispatch(
                dispatch_id=dispatch_id,
                claim_token=token,
                now=now,
                error_code=ImportErrorCode.BROKER_TEMPORARILY_UNAVAILABLE,
                next_attempt_at=now,
            )

    with factory() as session:
        dispatch = session.get(ImportDispatchOutbox, dispatch_id)
        assert dispatch is not None
        assert dispatch.status is OutboxStatus.PENDING
        assert dispatch.attempt_count == 5


def _factory_with_pending_dispatch() -> tuple[sessionmaker[Session], UUID]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    account_id, batch_id, job_id, dispatch_id = (uuid4() for _ in range(4))
    now = datetime.now(UTC)
    with factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"outbox-{account_id}@example.test",
                password_hash="test-only-password-hash",
            )
        )
        session.add(
            UploadBatch(
                id=batch_id,
                snapshot_id=uuid4(),
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="123456",
                idempotency_key=f"batch-{batch_id}",
                request_digest="b" * 64,
                status=UploadBatchStatus.CONFIRMED,
                item_count=1,
                total_byte_size=1,
                cleanup_after=now + timedelta(days=7),
            )
        )
        session.add(
            ImportJob(
                id=job_id,
                account_id=account_id,
                upload_batch_id=batch_id,
                idempotency_key=f"job-{job_id}",
                request_digest="a" * 64,
                manifest_schema_version="1.1",
                manifest_semantic_digest="c" * 64,
                manifest_json={"schema_version": "1.1"},
                status=ImportJobStatus.QUEUED,
            )
        )
        session.add(
            ImportDispatchOutbox(
                id=dispatch_id,
                account_id=account_id,
                import_job_id=job_id,
                dispatch_generation=1,
                task_id=f"import:{job_id}:" + "c" * 64 + ":1",
                next_attempt_at=now - timedelta(seconds=1),
            )
        )
    return factory, dispatch_id
