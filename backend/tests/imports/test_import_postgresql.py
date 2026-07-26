from __future__ import annotations

import os
import inspect
import re
import subprocess
import time
from types import SimpleNamespace
from typing import cast
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.accounts.models import Account
from app.modules.audit.service import AuditService
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob
from app.modules.imports.repository import ImportRepository
from app.modules.imports.service import ImportService
from app.core.container import AppContainer
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)
from app.modules.storage.repository import UploadBatchRepository
from app.modules.storage.types import StoredObjectMetadata
from tests.postgresql_safety import (
    require_destructive_postgresql_test_target,
    verify_live_postgresql_test_identity,
)
from tests.imports import test_worker as worker_test_support


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
CONTAINER_SCRIPT = REPOSITORY_ROOT / "scripts" / "验证-T06-容器集成.ps1"


def _assert_windows_process_absent(process_id: int) -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            (
                f"if (Get-Process -Id {process_id} -ErrorAction SilentlyContinue) "
                "{ exit 1 }"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert completed.returncode == 0, completed.stderr


@pytest.mark.skipif(os.name != "nt", reason="PowerShell safety probe runs on the controller")
def test_container_integration_script_exposes_a_no_network_safety_probe() -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateSafetyOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )

    assert completed.returncode == 0, completed.stderr
    assert "SAFETY_VALIDATION_PASSED" in completed.stdout
    assert "ozon-t06-verify-" in completed.stdout


@pytest.mark.skipif(os.name != "nt", reason="PowerShell safety probe runs on the controller")
def test_container_integration_script_rejects_a_production_path_before_network() -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateSafetyOnly",
            "-SafetyProbeRemoteDirectory",
            "/opt/ozon-production",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )

    assert completed.returncode != 0
    assert "ISOLATION_GUARD_REJECTED" in f"{completed.stdout}\n{completed.stderr}"


def test_container_script_bounds_transport_remote_commands_and_cleanup() -> None:
    content = CONTAINER_SCRIPT.read_text(encoding="utf-8")

    for marker in (
        "ConnectTimeout=15",
        "ServerAliveInterval=15",
        "ServerAliveCountMax=3",
        "timeout --signal=TERM",
        "--rmi local",
        "docker image rm",
        "com.docker.compose.project",
        "delete-exact-random-directory",
    ):
        assert marker in content


def test_native_wall_clock_probe_terminates_hung_process_without_leaking_output() -> None:
    started = time.monotonic()
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateNativeTimeoutOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    elapsed = time.monotonic() - started
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    assert elapsed < 8
    assert "NATIVE_TIMEOUT_PROBE_PASSED" in combined
    assert "NATIVE_PROCESS_TIMEOUT:native-timeout-probe" in combined
    assert "PROCESS_TREE_TERMINATION_VERIFIED" in combined
    assert "probe-secret-must-not-leak" not in combined


def test_taskkill_failure_uses_fallback_and_confirms_target_exit() -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateTerminationFallbackOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    assert "TASKKILL_FAILURE_SIMULATED" in combined
    assert "FALLBACK_PROCESS_TREE_VERIFIED" in combined
    assert "NATIVE_PROCESS_TERMINATION_FAILED" not in combined
    assert "probe-secret-must-not-leak" not in combined
    parent_match = re.search(r"FALLBACK_PARENT_PID=(\d+)", combined)
    child_match = re.search(r"FALLBACK_CHILD_PID=(\d+)", combined)
    assert parent_match is not None, combined
    assert child_match is not None, combined
    _assert_windows_process_absent(int(parent_match.group(1)))
    _assert_windows_process_absent(int(child_match.group(1)))


def test_taskkill_terminator_timeout_confirms_terminator_exit() -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateTerminatorTimeoutOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    assert "TASKKILL_TERMINATOR_TIMEOUT_SIMULATED" in combined
    assert "TASKKILL_TERMINATOR_EXIT_VERIFIED" in combined
    assert "NATIVE_PROCESS_TERMINATOR_FAILED" not in combined
    assert "probe-secret-must-not-leak" not in combined
    terminator_match = re.search(r"TERMINATOR_PID=(\d+)", combined)
    assert terminator_match is not None, combined
    _assert_windows_process_absent(int(terminator_match.group(1)))


def test_snapshot_failure_still_terminates_held_root_process() -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateSnapshotFailureOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    assert "SNAPSHOT_FAILURE_RECORDED" in combined
    assert "SNAPSHOT_FAILURE_ROOT_TERMINATED" in combined
    root_match = re.search(r"SNAPSHOT_FAILURE_ROOT_PID=(\d+)", combined)
    assert root_match is not None, combined
    _assert_windows_process_absent(int(root_match.group(1)))


def test_member_failure_does_not_block_remaining_tree_cleanup() -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateMemberFailureOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    assert "MEMBER_FAILURE_RECORDED" in combined
    assert "MEMBER_FAILURE_REMAINING_TREE_TERMINATED" in combined
    parent_match = re.search(r"MEMBER_FAILURE_PARENT_PID=(\d+)", combined)
    child_match = re.search(r"MEMBER_FAILURE_CHILD_PID=(\d+)", combined)
    assert parent_match is not None, combined
    assert child_match is not None, combined
    _assert_windows_process_absent(int(parent_match.group(1)))
    _assert_windows_process_absent(int(child_match.group(1)))


def test_process_tree_cleanup_uses_pinned_process_handles_not_pid_relookup() -> None:
    content = CONTAINER_SCRIPT.read_text(encoding="utf-8")
    cleanup = content.split("function Stop-AndVerifyNativeProcessTree", maxsplit=1)[1]
    cleanup = cleanup.split("function Invoke-BoundedTaskkill", maxsplit=1)[0]

    assert "GetProcessById" not in cleanup
    assert "StartTime" in content
    assert ".Handle" in content
    assert "OwnsProcess" in content


def test_remote_command_encoding_round_trips_as_one_native_argument_without_network() -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateRemoteEncodingOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    assert "REMOTE_COMMAND_ROUNDTRIP_PASSED" in combined
    assert "ssh.exe" not in combined


def test_post_catalog_fault_helper_forces_the_process_to_exit_nonzero() -> None:
    source = inspect.getsource(worker_test_support.live_seed_post_catalog_crash)

    assert "os._exit(91)" in source


def test_live_helpers_bind_project_celery_tasks_to_redis() -> None:
    celery_app, run_task, dispatch_task = worker_test_support._live_project_celery_tasks()

    assert str(celery_app.conf.broker_url).startswith("redis://")
    assert run_task.app is celery_app
    assert dispatch_task.app is celery_app


def test_live_object_is_written_to_configured_bucket_and_verified_by_head() -> None:
    events: list[tuple[str, str]] = []
    payload = b"same-object-through-import"

    class FakeS3:
        def create_bucket(self, *, Bucket: str) -> None:
            events.append(("create_bucket", Bucket))

        def put_object(self, **kwargs: object) -> None:
            events.append(("put_object", str(kwargs["Bucket"])))

    class FakeStorage:
        def head(self, *, object_key: str) -> StoredObjectMetadata:
            events.append(("head", object_key))
            return StoredObjectMetadata(
                byte_size=len(payload),
                content_type="image/jpeg",
                checksum_sha256_base64="placeholder",
            )

    container = cast(
        AppContainer,
        SimpleNamespace(
            settings=SimpleNamespace(s3_bucket="ozon-t06-verify-unit"),
            s3_client=FakeS3(),
            object_storage=FakeStorage(),
        ),
    )

    worker_test_support._live_upload_and_verify_object(
        container=container,
        object_key="original/verify.jpg",
        payload=payload,
        expected_checksum="placeholder",
    )

    assert events == [
        ("create_bucket", "ozon-t06-verify-unit"),
        ("put_object", "ozon-t06-verify-unit"),
        ("head", "original/verify.jpg"),
    ]


@pytest.fixture(scope="module")
def postgresql_factory() -> sessionmaker[Session]:
    if os.environ.get("MIGRATION_TEST_DATABASE_URL") is None:
        pytest.skip("PostgreSQL import concurrency tests require MIGRATION_TEST_DATABASE_URL")
    target = require_destructive_postgresql_test_target()
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", target.url)
    engine = create_engine(target.url, isolation_level="READ COMMITTED")
    setup_complete = False
    try:
        with engine.connect() as connection:
            verify_live_postgresql_test_identity(connection, target)
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        setup_complete = True
        yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    finally:
        engine.dispose()
        if setup_complete:
            command.downgrade(config, "base")


def _manifest() -> dict[str, object]:
    return {
        "schema_version": "1.1",
        "source": {
            "platform": "1688",
            "product_url": "https://detail.1688.com/offer/123456.html",
            "supplier_product_id": "123456",
            "captured_at": "2026-07-25T00:00:00Z",
        },
        "product": {"title_zh": "并发导入测试商品"},
        "skus": [
            {
                "supplier_sku_id": "sku-concurrent",
                "supplier_sku_name_zh": "并发款",
                "attributes": [{"name_zh": "颜色", "value_zh": "红色"}],
                "asset_client_ids": ["img-1"],
            }
        ],
        "assets": [
            {
                "client_id": "img-1",
                "kind": "product_image",
                "filename": "product.jpg",
                "sha256": "a" * 64,
                "content_type": "image/jpeg",
                "byte_size": 123,
            }
        ],
    }


def _seed_confirmed_batch(factory: sessionmaker[Session]) -> tuple[UUID, UUID]:
    account_id, batch_id = uuid4(), uuid4()
    now = datetime.now(UTC)
    with factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"import-pg-{account_id}@example.test",
                password_hash="test-only-password-hash",
            )
        )
        session.flush()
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
                total_byte_size=123,
                cleanup_after=now + timedelta(days=1),
                confirmed_at=now,
            )
        )
        session.flush()
        session.add(
            UploadItem(
                id=uuid4(),
                batch_id=batch_id,
                client_id="img-1",
                object_key=f"verify/{batch_id}/product.jpg",
                original_filename="product.jpg",
                content_type="image/jpeg",
                byte_size=123,
                sha256_hex="a" * 64,
                checksum_sha256_base64="q" * 44,
                status=UploadItemStatus.CONFIRMED,
                confirmed_at=now,
            )
        )
    return account_id, batch_id


def test_concurrent_create_has_one_job_and_one_request_digest(
    postgresql_factory: sessionmaker[Session],
) -> None:
    factory = postgresql_factory
    account_id, batch_id = _seed_confirmed_batch(factory)
    barrier = Barrier(2)

    def create_import() -> tuple[UUID, str]:
        with factory.begin() as session:
            service = ImportService(
                session=session,
                repository=ImportRepository(session),
                upload_batch_repository=UploadBatchRepository(session),
                audit_service=AuditService(),
                session_factory=factory,
            )
            barrier.wait(timeout=5)
            view, _created = service.create(
                account_id=account_id,
                actor_id=account_id,
                idempotency_key="concurrent-001",
                request_id=f"concurrent-{uuid4()}",
                upload_batch_id=batch_id,
                manifest=_manifest(),
            )
            stored = session.get(ImportJob, view.id)
            assert stored is not None
            return view.id, stored.request_digest

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [
            future.result(timeout=20)
            for future in (executor.submit(create_import), executor.submit(create_import))
        ]

    assert len({job_id for job_id, _digest in results}) == 1
    assert len({digest for _job_id, digest in results}) == 1
    with factory() as session:
        assert session.scalar(
            select(func.count())
            .select_from(ImportJob)
            .where(
                ImportJob.account_id == account_id,
                ImportJob.idempotency_key == "concurrent-001",
            )
        ) == 1


def test_two_dispatchers_do_not_claim_same_outbox_row(
    postgresql_factory: sessionmaker[Session],
) -> None:
    factory = postgresql_factory
    account_id, batch_id = _seed_confirmed_batch(factory)
    now = datetime.now(UTC)
    with factory.begin() as session:
        job = ImportJob(
            id=uuid4(),
            account_id=account_id,
            upload_batch_id=batch_id,
            idempotency_key=f"claim-{uuid4()}",
            request_digest="c" * 64,
            manifest_schema_version="1.1",
            manifest_semantic_digest="d" * 64,
            manifest_json=_manifest(),
            status=ImportJobStatus.QUEUED,
        )
        session.add(job)
        session.flush()
        for generation in (1, 2):
            session.add(
                ImportDispatchOutbox(
                    id=uuid4(),
                    account_id=account_id,
                    import_job_id=job.id,
                    dispatch_generation=generation,
                    task_id=f"import:{job.id}:{'d' * 64}:{generation}",
                    next_attempt_at=now,
                    created_at=now + timedelta(microseconds=generation),
                )
            )

    start = Barrier(2)
    locked = Barrier(2)

    def claim() -> set[UUID]:
        with factory.begin() as session:
            start.wait(timeout=5)
            rows = ImportRepository(session).claim_due_dispatches(
                now=now + timedelta(seconds=1),
                lease_duration=timedelta(seconds=60),
                limit=1,
            )
            locked.wait(timeout=5)
            return {row.id for row in rows}

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = [
            future.result(timeout=20)
            for future in (executor.submit(claim), executor.submit(claim))
        ]

    assert first
    assert second
    assert first.isdisjoint(second)
