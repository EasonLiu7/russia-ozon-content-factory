from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import yaml
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.celery_app import celery_app
from app.core.config import Settings
from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.imports.enums import ImportErrorCode, ImportJobStatus, OutboxStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob
from app.modules.imports.repository import ImportRepository
from app.modules.storage.models import UploadBatch, UploadBatchStatus
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


def test_celery_uses_json_utc_and_at_least_once_delivery() -> None:
    assert celery_app.conf.task_serializer == "json"
    assert celery_app.conf.result_serializer == "json"
    assert celery_app.conf.accept_content == ["json"]
    assert celery_app.conf.enable_utc is True
    assert celery_app.conf.timezone == "UTC"
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.worker_prefetch_multiplier == 1


def test_celery_limits_and_routes_all_background_tasks() -> None:
    assert celery_app.conf.task_soft_time_limit == 240
    assert celery_app.conf.task_time_limit == 300
    assert celery_app.conf.task_routes == {
        "imports.run_job": {"queue": "imports"},
        "imports.dispatch_outbox": {"queue": "imports"},
        "image_generation.run_job": {"queue": "ai-images"},
        "operations.sync_ozon_catalog": {"queue": "platform-sync"},
        "operations.sync_ozon_commerce": {"queue": "platform-sync"},
        "operations.sync_ozon_fulfillment": {"queue": "platform-sync"},
        "operations.sync_ozon_finance": {"queue": "platform-sync"},
    }


def test_worker_declares_and_consumes_all_declared_queues() -> None:
    compose = yaml.safe_load(
        (Path(__file__).resolve().parents[3] / "compose.yaml").read_text(encoding="utf-8")
    )

    assert set(celery_app.amqp.queues.keys()) == {
        "imports",
        "ai-images",
        "platform-sync",
    }
    assert celery_app.amqp.queues["imports"].exchange.name == "imports"
    assert celery_app.amqp.queues["imports"].routing_key == "imports"
    assert celery_app.amqp.queues["ai-images"].exchange.name == "ai-images"
    assert celery_app.amqp.queues["ai-images"].routing_key == "ai-images"
    assert celery_app.amqp.queues["platform-sync"].exchange.name == "platform-sync"
    assert celery_app.amqp.queues["platform-sync"].routing_key == "platform-sync"
    assert compose["services"]["worker"]["command"] == [
        "uv",
        "run",
        "celery",
        "--app",
        "app.celery_app:celery_app",
        "worker",
        "--loglevel=INFO",
        "--queues",
        "imports,ai-images,platform-sync",
    ]


def test_beat_dispatches_outbox_every_fifteen_seconds() -> None:
    schedule = celery_app.conf.beat_schedule["dispatch-import-outbox"]
    assert schedule["task"] == "imports.dispatch_outbox"
    assert schedule["schedule"] == 15.0


def test_celery_explicitly_loads_both_import_tasks() -> None:
    celery_app.loader.import_default_modules()

    assert "imports.run_job" in celery_app.tasks
    assert "imports.dispatch_outbox" in celery_app.tasks


def test_import_runtime_settings_have_bounded_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.import_task_soft_time_limit_seconds == 240
    assert settings.import_task_time_limit_seconds == 300
    assert settings.import_processing_lease_seconds == 360
    assert settings.import_outbox_lease_seconds == 60
    assert settings.import_outbox_batch_size == 50


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("import_task_soft_time_limit_seconds", 0),
        ("import_task_time_limit_seconds", 0),
        ("import_processing_lease_seconds", 0),
        ("import_outbox_lease_seconds", 0),
        ("import_outbox_batch_size", 0),
        ("import_outbox_batch_size", 1001),
    ],
)
def test_import_runtime_settings_reject_non_positive_or_unbounded_values(
    field: str, value: int
) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})


def test_import_runtime_settings_require_ordered_time_boundaries() -> None:
    with pytest.raises(ValidationError, match="hard time limit"):
        Settings(
            _env_file=None,
            import_task_soft_time_limit_seconds=300,
            import_task_time_limit_seconds=300,
        )

    with pytest.raises(ValidationError, match="processing lease"):
        Settings(
            _env_file=None,
            import_task_time_limit_seconds=300,
            import_processing_lease_seconds=300,
        )


def test_dispatch_task_has_stable_celery_name() -> None:
    from app.modules.imports.tasks import dispatch_import_outbox

    assert dispatch_import_outbox.name == "imports.dispatch_outbox"


def test_dispatcher_sends_one_string_argument_and_marks_claim_sent() -> None:
    from app.modules.imports.tasks import _dispatch_import_outbox

    factory, rows = _factory_with_pending_dispatches(1)
    sender = RecordingSender()
    now = datetime(2026, 7, 26, 8, 0, tzinfo=UTC)

    _dispatch_import_outbox(
        session_factory=factory,
        sender=sender,
        settings=Settings(_env_file=None),
        now=now,
        clock=MutableDispatchClock(now),
    )

    job_id, dispatch_id, task_id = rows[0]
    assert sender.calls == [
        ((str(INTERNAL_ORGANIZATION_ID), str(job_id)), task_id)
    ]
    with factory() as session:
        dispatch = session.get(ImportDispatchOutbox, dispatch_id)
        assert dispatch is not None
        assert dispatch.status is OutboxStatus.SENT
        assert dispatch.sent_at is not None
        assert dispatch.sent_at.replace(tzinfo=UTC) == now
        assert dispatch.claim_token is None
        assert dispatch.lease_until is None


def test_broker_failure_is_released_and_does_not_stop_later_dispatch() -> None:
    from app.modules.imports.tasks import _dispatch_import_outbox

    factory, rows = _factory_with_pending_dispatches(2)
    first_job_id, first_dispatch_id, first_task_id = rows[0]
    second_job_id, second_dispatch_id, second_task_id = rows[1]
    sender = RecordingSender(failing_task_ids={first_task_id})
    now = datetime(2026, 7, 26, 8, 0, tzinfo=UTC)

    _dispatch_import_outbox(
        session_factory=factory,
        sender=sender,
        settings=Settings(_env_file=None),
        now=now,
        clock=MutableDispatchClock(now),
    )

    assert sender.calls == [
        ((str(INTERNAL_ORGANIZATION_ID), str(first_job_id)), first_task_id),
        ((str(INTERNAL_ORGANIZATION_ID), str(second_job_id)), second_task_id),
    ]
    with factory.begin() as session:
        first = session.get(ImportDispatchOutbox, first_dispatch_id)
        second = session.get(ImportDispatchOutbox, second_dispatch_id)
        assert first is not None
        assert second is not None
        assert first.status is OutboxStatus.PENDING
        assert first.last_error_code == ImportErrorCode.BROKER_TEMPORARILY_UNAVAILABLE.value
        assert first.claim_token is None
        assert first.lease_until is None
        assert first.next_attempt_at is not None
        assert first.next_attempt_at.replace(tzinfo=UTC) == now + timedelta(seconds=5)
        assert second.status is OutboxStatus.SENT

        reclaimed = ImportRepository(session).claim_due_dispatches(
            now=now + timedelta(seconds=5),
            lease_duration=timedelta(seconds=60),
            limit=10,
        )
        assert [item.id for item in reclaimed] == [first_dispatch_id]


def test_slow_prior_send_bases_later_failure_backoff_on_actual_failure_time() -> None:
    from app.modules.imports import tasks

    factory, rows = _factory_with_pending_dispatches(2)
    first_job_id, first_dispatch_id, first_task_id = rows[0]
    second_job_id, second_dispatch_id, second_task_id = rows[1]
    batch_start = datetime(2026, 7, 26, 8, 0, tzinfo=UTC)
    clock = MutableDispatchClock(batch_start)
    sender = SlowFirstThenFailSender(
        clock=clock,
        slow_task_id=first_task_id,
        failing_task_id=second_task_id,
        elapsed=timedelta(seconds=30),
    )
    tasks._dispatch_import_outbox(
        session_factory=factory,
        sender=sender,
        settings=Settings(_env_file=None),
        now=batch_start,
        clock=clock,
    )

    assert sender.calls == [
        ((str(INTERNAL_ORGANIZATION_ID), str(first_job_id)), first_task_id),
        ((str(INTERNAL_ORGANIZATION_ID), str(second_job_id)), second_task_id),
    ]
    assert clock.calls == 2
    with factory() as session:
        first = session.get(ImportDispatchOutbox, first_dispatch_id)
        second = session.get(ImportDispatchOutbox, second_dispatch_id)
        assert first is not None
        assert second is not None
        assert first.sent_at is not None
        assert first.sent_at.replace(tzinfo=UTC) == batch_start + timedelta(seconds=30)
        assert second.status is OutboxStatus.PENDING
        assert second.next_attempt_at is not None
        assert second.next_attempt_at.replace(tzinfo=UTC) == (
            batch_start + timedelta(seconds=35)
        )


def test_dispatch_outcome_time_never_precedes_batch_start_when_clock_rolls_back() -> None:
    from app.modules.imports.tasks import _dispatch_import_outbox

    factory, rows = _factory_with_pending_dispatches(2)
    first_job_id, first_dispatch_id, first_task_id = rows[0]
    second_job_id, second_dispatch_id, second_task_id = rows[1]
    batch_start = datetime(2026, 7, 26, 8, 0, tzinfo=UTC)
    clock = MutableDispatchClock(batch_start - timedelta(seconds=30))
    sender = RecordingSender(failing_task_ids={first_task_id})

    _dispatch_import_outbox(
        session_factory=factory,
        sender=sender,
        settings=Settings(_env_file=None),
        now=batch_start,
        clock=clock,
    )

    assert sender.calls == [
        ((str(INTERNAL_ORGANIZATION_ID), str(first_job_id)), first_task_id),
        ((str(INTERNAL_ORGANIZATION_ID), str(second_job_id)), second_task_id),
    ]
    assert clock.calls == 2
    with factory() as session:
        first = session.get(ImportDispatchOutbox, first_dispatch_id)
        second = session.get(ImportDispatchOutbox, second_dispatch_id)
        assert first is not None
        assert second is not None
        assert first.next_attempt_at is not None
        assert first.next_attempt_at.replace(tzinfo=UTC) == (
            batch_start + timedelta(seconds=5)
        )
        assert second.sent_at is not None
        assert second.sent_at.replace(tzinfo=UTC) == batch_start


def test_dispatcher_never_claims_more_than_configured_batch_size() -> None:
    from app.modules.imports.tasks import _dispatch_import_outbox

    factory, rows = _factory_with_pending_dispatches(2)
    sender = RecordingSender()
    now = datetime(2026, 7, 26, 8, 0, tzinfo=UTC)

    _dispatch_import_outbox(
        session_factory=factory,
        sender=sender,
        settings=Settings(_env_file=None, import_outbox_batch_size=1),
        now=now,
        clock=MutableDispatchClock(now),
    )

    assert len(sender.calls) == 1
    with factory() as session:
        statuses = list(
            session.scalars(
                select(ImportDispatchOutbox.status).order_by(
                    ImportDispatchOutbox.created_at,
                    ImportDispatchOutbox.id,
                )
            )
        )
        assert statuses.count(OutboxStatus.SENT) == 1
        assert statuses.count(OutboxStatus.PENDING) == 1


def test_broker_retry_uses_deterministic_capped_backoff_without_new_generation() -> None:
    from app.modules.imports.tasks import _dispatch_import_outbox

    factory, rows = _factory_with_pending_dispatches(1)
    job_id, dispatch_id, task_id = rows[0]
    sender = RecordingSender(failing_task_ids={task_id})
    current = datetime(2026, 7, 26, 8, 0, tzinfo=UTC)

    for attempt_count, delay_seconds in enumerate(
        (5, 10, 20, 40, 80, 160, 300, 300),
        start=1,
    ):
        _dispatch_import_outbox(
            session_factory=factory,
            sender=sender,
            settings=Settings(_env_file=None),
            now=current,
            clock=MutableDispatchClock(current),
        )
        with factory() as session:
            dispatch = session.get(ImportDispatchOutbox, dispatch_id)
            assert dispatch is not None
            assert dispatch.status is OutboxStatus.PENDING
            assert dispatch.attempt_count == attempt_count
            assert dispatch.next_attempt_at is not None
            next_attempt_at = dispatch.next_attempt_at.replace(tzinfo=UTC)
            assert next_attempt_at == current + timedelta(seconds=delay_seconds)
            assert dispatch.last_error_code == (
                ImportErrorCode.BROKER_TEMPORARILY_UNAVAILABLE.value
            )
            assert dispatch.import_job_id == job_id
            assert dispatch.dispatch_generation == 1
            assert dispatch.task_id == task_id
        current = next_attempt_at

    assert len(sender.calls) == 8


def test_broker_retry_backoff_caps_before_large_attempt_counts_can_overflow() -> None:
    from app.modules.imports.tasks import _broker_retry_delay

    assert _broker_retry_delay(7) == timedelta(seconds=300)
    assert _broker_retry_delay(2_147_483_647) == timedelta(seconds=300)


class RecordingSender:
    def __init__(self, *, failing_task_ids: set[str] | None = None) -> None:
        self.failing_task_ids = failing_task_ids or set()
        self.calls: list[tuple[tuple[str, ...], str]] = []

    def apply_async(self, *, args: tuple[str, ...], task_id: str) -> None:
        self.calls.append((args, task_id))
        if task_id in self.failing_task_ids:
            raise ConnectionError("synthetic broker outage")


class MutableDispatchClock:
    def __init__(self, value: datetime) -> None:
        self.value = value
        self.calls = 0

    def __call__(self) -> datetime:
        self.calls += 1
        return self.value

    def advance(self, elapsed: timedelta) -> None:
        self.value += elapsed


class SlowFirstThenFailSender:
    def __init__(
        self,
        *,
        clock: MutableDispatchClock,
        slow_task_id: str,
        failing_task_id: str,
        elapsed: timedelta,
    ) -> None:
        self._clock = clock
        self._slow_task_id = slow_task_id
        self._failing_task_id = failing_task_id
        self._elapsed = elapsed
        self.calls: list[tuple[tuple[str, ...], str]] = []

    def apply_async(self, *, args: tuple[str, ...], task_id: str) -> None:
        self.calls.append((args, task_id))
        if task_id == self._slow_task_id:
            self._clock.advance(self._elapsed)
        if task_id == self._failing_task_id:
            raise ConnectionError("synthetic broker outage")


def _factory_with_pending_dispatches(
    count: int,
) -> tuple[sessionmaker[Session], list[tuple[UUID, UUID, str]]]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    account_id = uuid4()
    now = datetime(2026, 7, 26, 7, 59, tzinfo=UTC)
    rows: list[tuple[UUID, UUID, str]] = []
    with factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"celery-{account_id}@example.test",
                password_hash="test-only-password-hash",
            )
        )
        for generation in range(1, count + 1):
            batch_id = uuid4()
            job_id = uuid4()
            dispatch_id = uuid4()
            digest = f"{generation:064d}"
            task_id = f"import:{job_id}:{digest}:{generation}"
            session.add(
                UploadBatch(
                    id=batch_id,
                    snapshot_id=uuid4(),
                    account_id=account_id,
                    source_platform="1688",
                    supplier_product_id=f"celery-product-{generation}",
                    idempotency_key=f"batch-{batch_id}",
                    request_digest=f"{generation:064x}",
                    status=UploadBatchStatus.CONFIRMED,
                    item_count=1,
                    total_byte_size=1,
                    created_at=now,
                    cleanup_after=now + timedelta(days=7),
                )
            )
            session.add(
                ImportJob(
                    id=job_id,
                    account_id=account_id,
                    upload_batch_id=batch_id,
                    idempotency_key=f"job-{job_id}",
                    request_digest=f"{generation:064x}",
                    manifest_schema_version="1.1",
                    manifest_semantic_digest=digest,
                    manifest_json={"schema_version": "1.1"},
                    status=ImportJobStatus.QUEUED,
                    created_at=now + timedelta(microseconds=generation),
                )
            )
            session.add(
                ImportDispatchOutbox(
                    id=dispatch_id,
                    account_id=account_id,
                    import_job_id=job_id,
                    dispatch_generation=generation,
                    task_id=task_id,
                    created_at=now + timedelta(microseconds=generation),
                    next_attempt_at=now,
                )
            )
            rows.append((job_id, dispatch_id, task_id))
    return factory, rows
