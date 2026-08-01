from __future__ import annotations

import os
import inspect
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
controller_only = pytest.mark.skipif(
    os.name != "nt",
    reason="Windows controller and PowerShell repository probe",
)


@controller_only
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


@controller_only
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


@controller_only
def test_container_script_bounds_transport_remote_commands_and_cleanup() -> None:
    content = CONTAINER_SCRIPT.read_text(encoding="utf-8")
    test_runner = content.split("  test-runner:", maxsplit=1)[1]
    test_runner = test_runner.split("'@", maxsplit=1)[0]
    test_runner_volumes = [
        line.strip().removeprefix("- ")
        for line in test_runner.splitlines()
        if line.startswith("      - ")
    ]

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
    assert test_runner_volumes == [
        "./.wp08-state:/state",
        "./compose.yaml:/compose.yaml:ro",
    ]
    assert (REPOSITORY_ROOT / "compose.yaml").is_file()
    assert "IMPORT_OUTBOX_BATCH_SIZE=" not in content


@controller_only
def test_native_wall_clock_probe_terminates_held_process_without_leaking_output() -> None:
    started = time.monotonic()
    completed = subprocess.run(
        [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(CONTAINER_SCRIPT), "-ValidateNativeTimeoutOnly",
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
    assert "NATIVE_HELD_PROCESS_TERMINATED" in combined
    assert "probe-secret-must-not-leak" not in combined


@controller_only
def test_native_invoker_rejects_every_non_whitelisted_executable_before_start() -> None:
    completed = subprocess.run(
        [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(CONTAINER_SCRIPT), "-ValidateExecutableWhitelistOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    for executable in ("powershell.exe", "cmd.exe", "arbitrary.exe"):
        assert f"EXECUTABLE_WHITELIST_REJECTED={executable}" in combined
    assert "forbidden-executable-started" not in combined


@controller_only
def test_whitelisted_git_propagates_zero_and_controlled_nonzero_exit_codes() -> None:
    completed = subprocess.run(
        [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(CONTAINER_SCRIPT), "-ValidateWhitelistExitCodeOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    assert "WHITELIST_EXIT_CODE_ZERO_VERIFIED" in combined
    assert "WHITELIST_EXIT_CODE_NONZERO_VERIFIED" in combined
    assert "COMMAND_EXIT_CODE=0" in combined
    assert "COMMAND_EXIT_CODE=128" in combined


@controller_only
def test_native_invoker_has_no_pid_or_tree_termination_mechanism() -> None:
    content = CONTAINER_SCRIPT.read_text(encoding="utf-8")

    for forbidden in (
        "taskkill",
        "Toolhelp",
        "GetProcessById",
        "JobObject",
        "scp.exe",
        "Invoke-Scp",
    ):
        assert forbidden not in content
    assert '[ValidateSet("git.exe", "ssh.exe")]' in content
    assert "$process.Handle" in content
    assert "$process.Kill()" in content
    assert "$process.WaitForExit(2000)" in content


@controller_only
def test_uploads_use_fixed_ssh_stdin_binary_stream_with_one_total_deadline() -> None:
    content = CONTAINER_SCRIPT.read_text(encoding="utf-8")

    assert "timeout --signal=TERM --kill-after=30s" in content
    assert "$localWallClockTimeout = $RemoteTimeoutSeconds + 45" in content
    upload = content.split("function Invoke-SshUpload", maxsplit=1)[1]
    upload = upload.split("function New-BoundedRemoteCommand", maxsplit=1)[0]
    assert '$startInfo.FileName = "ssh.exe"' in upload
    assert "New-BoundedStdinRemoteCommand" in upload
    assert "$startInfo.RedirectStandardInput = $true" in upload
    assert "$sourceStream.CopyToAsync($process.StandardInput.BaseStream)" in upload
    assert "$process.StandardInput.Close()" in upload
    assert "$transportPreamble = [byte[]](0xEF, 0xBB, 0xBF)" in upload
    assert (
        "$process.StandardInput.BaseStream.Write(\n"
        "            $transportPreamble," in upload
    )
    assert "Stop-HeldProcessAtDeadline -Process $process" in upload
    assert "$copyTask = $null" in upload
    assert "$outputTask = $null" in upload
    assert "$errorTask = $null" in upload
    assert "Complete-SshUploadCopyTask" in upload
    assert "Complete-SshUploadReadTask" in upload
    assert "$CopyTask.Wait(2000)" in content
    assert "SSH_UPLOAD_COPY_TERMINATION_FAILED" in content
    assert "SSH_UPLOAD_READ_TASK_TERMINATION_FAILED" in content
    assert "$deferredError" in upload
    assert "$Process.WaitForExit(2000)" in content
    assert "Get-SshUploadRemoteCommand -Label $Label" in upload
    assert "-Directory $remoteDirectory" in content
    assert "-Project $composeProject" in content
    assert "-RunIdentifier $runId" in content
    assert "[string]$RemoteTarget" not in upload
    assert "[string]$RemoteDirectory" not in upload
    assert content.count("Invoke-SshUpload `") == 3
    for target in ("source.tar", ".wp08.env", ".wp08-compose.yaml"):
        assert f"dd bs=1 skip=3 status=none > '$remoteDirectory/{target}'" in content


@controller_only
def test_ssh_upload_guard_allows_only_three_targets_in_the_current_run() -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateSshUploadGuardOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    for label in (
        "upload-tracked-source",
        "upload-temporary-environment",
        "upload-isolated-compose",
    ):
        assert f"SSH_UPLOAD_GUARD_ALLOWED={label}" in combined
        assert f"SSH_UPLOAD_GUARD_COMMAND_VERIFIED={label}" in combined
    assert "SSH_UPLOAD_GUARD_REJECTED_NON_RUN_TARGET" in combined


@controller_only
def test_stdin_remote_command_executes_binary_payload_without_consuming_stdin() -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateSshStdinRemoteCommandOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    assert "SSH_STDIN_REMOTE_ARGV_BASE64_VERIFIED" in combined
    assert "SSH_STDIN_REMOTE_BINARY_READ_VERIFIED" in combined
    assert "LOCAL_TCP_SSH_CLIENT_WRITE_OBSERVED" in combined


@controller_only
def test_cleanup_command_is_exact_and_has_no_local_command_substitution() -> None:
    content = CONTAINER_SCRIPT.read_text(encoding="utf-8")
    assert "$(basename" not in content

    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateCleanupCommandOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    assert "EXACT_CLEANUP_COMMAND_VERIFIED" in combined
    assert "CLEANUP_COMMAND_REMOTE_EXECUTION_VERIFIED" in combined


@controller_only
def test_ssh_stdin_probe_preserves_nul_eof_and_exit_code_propagation() -> None:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateSshUploadStreamOnly",
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"

    assert completed.returncode == 0, combined
    assert "SSH_STDIN_BINARY_NUL_ROUNDTRIP_PASSED" in combined
    assert "SSH_STDIN_EOF_VERIFIED" in combined
    assert "SSH_STDIN_EXIT_CODE_ZERO_VERIFIED" in combined
    assert "SSH_STDIN_EXIT_CODE_NONZERO_VERIFIED" in combined


@controller_only
def test_ssh_upload_timeout_terminates_held_local_ssh_without_output_leak() -> None:
    started = time.monotonic()
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CONTAINER_SCRIPT),
            "-ValidateSshUploadTimeoutOnly",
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
    assert "SSH_UPLOAD_HELD_PROCESS_TERMINATED" in combined
    assert "COPY_TASK_TERMINATION_VERIFIED" in combined
    assert "READ_TASK_TERMINATION_VERIFIED" in combined
    assert "SSH_UPLOAD_PRIMARY_TIMEOUT_PRESERVED" in combined
    assert "probe-secret-must-not-leak" not in combined


@controller_only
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
