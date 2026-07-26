from __future__ import annotations

import base64
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedPrincipal
from app.modules.accounts.models import Account
from app.modules.catalog import canonicalize_manifest
from app.modules.catalog.models import CaptureSnapshot, SnapshotStatus, SourceProduct
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportJob, ImportJobTransition
from app.modules.storage.models import UploadBatch, UploadBatchStatus


FIXED_TIME = datetime(2026, 7, 27, 8, 0, tzinfo=UTC)
MANIFEST = {
    "schema_version": "1.1",
    "source": {
        "platform": "1688",
        "product_url": "https://detail.1688.com/offer/123456.html",
        "supplier_product_id": "123456",
        "captured_at": "2026-07-27T07:00:00Z",
    },
    "product": {"title_zh": "账户隔离分页测试商品"},
    "skus": [
        {
            "supplier_sku_id": "sku-1",
            "supplier_sku_name_zh": "红色",
            "attributes": [{"name_zh": "颜色", "value_zh": "红色"}],
            "asset_client_ids": ["asset-1"],
        },
        {
            "supplier_sku_id": "sku-2",
            "supplier_sku_name_zh": "蓝色",
            "attributes": [{"name_zh": "颜色", "value_zh": "蓝色"}],
            "asset_client_ids": ["asset-1"],
        },
    ],
    "assets": [
        {
            "client_id": "asset-1",
            "kind": "product_image",
            "filename": "product.jpg",
            "sha256": "1" * 64,
            "content_type": "image/jpeg",
            "byte_size": 321,
        }
    ],
}
PERSISTED_MANIFEST = canonicalize_manifest(MANIFEST).persisted


def test_import_list_is_account_scoped_stable_filtered_and_has_no_side_effects(
    client: TestClient,
    session: Session,
    owner: AuthenticatedPrincipal,
) -> None:
    same_time_lower = UUID("00000000-0000-0000-0000-000000000001")
    same_time_higher = UUID("00000000-0000-0000-0000-000000000002")
    older_succeeded = UUID("00000000-0000-0000-0000-000000000003")
    oldest_retryable = UUID("00000000-0000-0000-0000-000000000004")
    outsider = _add_account(session, email="outsider@example.test")

    higher = _add_job(
        session,
        account_id=owner.account_id,
        job_id=same_time_higher,
        status=ImportJobStatus.FAILED_BLOCKED,
        created_at=FIXED_TIME,
    )
    lower = _add_job(
        session,
        account_id=owner.account_id,
        job_id=same_time_lower,
        status=ImportJobStatus.QUEUED,
        created_at=FIXED_TIME,
    )
    succeeded = _add_job(
        session,
        account_id=owner.account_id,
        job_id=older_succeeded,
        status=ImportJobStatus.SUCCEEDED,
        created_at=FIXED_TIME - timedelta(minutes=1),
        with_snapshot=True,
    )
    retryable = _add_job(
        session,
        account_id=owner.account_id,
        job_id=oldest_retryable,
        status=ImportJobStatus.FAILED_RETRYABLE,
        created_at=FIXED_TIME - timedelta(minutes=2),
    )
    _add_job(
        session,
        account_id=outsider.id,
        job_id=UUID("ffffffff-ffff-ffff-ffff-ffffffffffff"),
        status=ImportJobStatus.QUEUED,
        created_at=FIXED_TIME + timedelta(hours=1),
    )

    _add_transition(
        session,
        job=higher,
        target=ImportJobStatus.FAILED_BLOCKED,
        request_id="failed-blocked-old",
        created_at=FIXED_TIME - timedelta(seconds=3),
    )
    _add_transition(
        session,
        job=higher,
        target=ImportJobStatus.FAILED_RETRYABLE,
        request_id="newer-other-failure-must-not-win",
        created_at=FIXED_TIME - timedelta(seconds=1),
    )
    _add_transition(
        session,
        job=higher,
        target=ImportJobStatus.FAILED_BLOCKED,
        request_id="failed-blocked-current-latest",
        created_at=FIXED_TIME - timedelta(seconds=2),
    )
    _add_transition(
        session,
        job=lower,
        target=ImportJobStatus.FAILED_RETRYABLE,
        request_id="historical-failure-must-be-null",
        created_at=FIXED_TIME - timedelta(days=1),
    )
    _add_transition(
        session,
        job=retryable,
        target=ImportJobStatus.FAILED_RETRYABLE,
        request_id="failed-retryable-current",
        created_at=FIXED_TIME - timedelta(minutes=2),
    )
    session.commit()

    before_jobs = session.scalar(select(func.count()).select_from(ImportJob))
    before_transitions = session.scalar(select(func.count()).select_from(ImportJobTransition))

    first = client.get("/api/v1/imports", params={"limit": 2})
    assert first.status_code == 200
    first_body = first.json()
    assert [item["id"] for item in first_body["items"]] == [
        str(same_time_higher),
        str(same_time_lower),
    ]
    assert first_body["items"][0]["last_error_request_id"] == (
        "failed-blocked-current-latest"
    )
    assert first_body["items"][1]["last_error_request_id"] is None
    assert first_body["next_cursor"]
    decoded_cursor = base64.urlsafe_b64decode(
        first_body["next_cursor"] + "=" * (-len(first_body["next_cursor"]) % 4)
    ).decode("utf-8")
    assert str(owner.account_id) not in decoded_cursor
    assert "owner@example.com" not in decoded_cursor

    second = client.get(
        "/api/v1/imports",
        params={"limit": 2, "cursor": first_body["next_cursor"]},
    )
    assert second.status_code == 200
    second_body = second.json()
    assert [item["id"] for item in second_body["items"]] == [
        str(older_succeeded),
        str(oldest_retryable),
    ]
    assert second_body["next_cursor"] is None
    assert {
        item["id"] for item in first_body["items"] + second_body["items"]
    } == {
        str(same_time_higher),
        str(same_time_lower),
        str(older_succeeded),
        str(oldest_retryable),
    }

    succeeded_snapshot = session.get(CaptureSnapshot, succeeded.snapshot_id)
    assert succeeded_snapshot is not None
    succeeded_item = second_body["items"][0]
    assert succeeded_item["source_product_id"] == str(succeeded_snapshot.source_product_id)
    assert succeeded_item["supplier_product_id"] == "123456"
    assert succeeded_item["title_zh"] == "账户隔离分页测试商品"
    assert succeeded_item["declared_asset_count"] == 1
    assert succeeded_item["declared_sku_count"] == 2
    assert succeeded_item["last_error_request_id"] is None
    assert second_body["items"][1]["last_error_request_id"] == (
        "failed-retryable-current"
    )

    filtered = client.get(
        "/api/v1/imports",
        params={"status": ImportJobStatus.SUCCEEDED.value},
    )
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()["items"]] == [
        str(older_succeeded)
    ]

    changed_scope = client.get(
        "/api/v1/imports",
        params={
            "limit": 2,
            "cursor": first_body["next_cursor"],
            "status": ImportJobStatus.QUEUED.value,
        },
    )
    assert changed_scope.status_code == 422

    client.app.state.test_principal = AuthenticatedPrincipal(
        account_id=outsider.id,
        email_normalized=outsider.email_normalized,
        roles=owner.roles,
        capabilities=owner.capabilities,
    )
    changed_account = client.get(
        "/api/v1/imports",
        params={"limit": 2, "cursor": first_body["next_cursor"]},
    )
    assert changed_account.status_code == 422
    client.app.state.test_principal = owner

    for invalid_params in (
        {"limit": 0},
        {"limit": 101},
        {"cursor": "%%%"},
        {"status": "NOT_A_REAL_STATUS"},
    ):
        assert client.get("/api/v1/imports", params=invalid_params).status_code == 422

    after_jobs = session.scalar(select(func.count()).select_from(ImportJob))
    after_transitions = session.scalar(select(func.count()).select_from(ImportJobTransition))
    assert (after_jobs, after_transitions) == (before_jobs, before_transitions)


def test_import_list_response_is_a_sensitive_field_allowlist(
    client: TestClient,
    session: Session,
    owner: AuthenticatedPrincipal,
) -> None:
    job = _add_job(
        session,
        account_id=owner.account_id,
        job_id=UUID("00000000-0000-0000-0000-000000000100"),
        status=ImportJobStatus.QUEUED,
        created_at=FIXED_TIME,
    )
    session.commit()

    response = client.get("/api/v1/imports")

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert set(item) == {
        "id",
        "status",
        "supplier_product_id",
        "title_zh",
        "declared_asset_count",
        "declared_sku_count",
        "snapshot_id",
        "source_product_id",
        "retry_count",
        "next_retry_at",
        "error_code",
        "last_error_request_id",
        "created_at",
        "updated_at",
    }
    assert {key: value for key, value in item.items() if key not in {"created_at", "updated_at"}} == {
        "id": str(job.id),
        "status": "QUEUED",
        "supplier_product_id": "123456",
        "title_zh": "账户隔离分页测试商品",
        "declared_asset_count": 1,
        "declared_sku_count": 2,
        "snapshot_id": None,
        "source_product_id": None,
        "retry_count": 0,
        "next_retry_at": None,
        "error_code": None,
        "last_error_request_id": None,
    }
    serialized = response.text
    for forbidden in (
        "manifest",
        "request_digest",
        str(job.upload_batch_id),
        "object_key",
        "product_url",
        "https://",
        "idempotency-secret",
    ):
        assert forbidden not in serialized


def test_import_list_uses_one_job_query_and_one_bounded_transition_query(
    client: TestClient,
    session: Session,
    owner: AuthenticatedPrincipal,
) -> None:
    for index in range(3):
        job = _add_job(
            session,
            account_id=owner.account_id,
            job_id=UUID(f"00000000-0000-0000-0000-{index + 200:012d}"),
            status=ImportJobStatus.FAILED_BLOCKED,
            created_at=FIXED_TIME - timedelta(minutes=index),
        )
        _add_transition(
            session,
            job=job,
            target=ImportJobStatus.FAILED_BLOCKED,
            request_id=f"failure-{index}",
            created_at=job.created_at,
        )
    session.commit()

    engine = session.get_bind()
    assert isinstance(engine, Engine)
    with _record_select_statements(engine) as statements:
        response = client.get("/api/v1/imports", params={"limit": 3})

    assert response.status_code == 200
    business_selects = [
        statement
        for statement in statements
        if "FROM import_jobs" in statement or "FROM import_job_transitions" in statement
    ]
    assert len(business_selects) == 2
    assert sum("FROM import_jobs" in statement for statement in business_selects) == 1
    assert sum(
        "FROM import_job_transitions" in statement for statement in business_selects
    ) == 1
    transition_query = next(
        statement
        for statement in business_selects
        if "FROM import_job_transitions" in statement
    )
    assert "import_job_transitions.account_id" in transition_query
    assert (
        "(import_job_transitions.import_job_id, "
        "import_job_transitions.to_status) IN"
    ) in transition_query


def test_import_list_rejects_invalid_historical_manifest_without_leaking_it(
    client: TestClient,
    session: Session,
    owner: AuthenticatedPrincipal,
) -> None:
    job = _add_job(
        session,
        account_id=owner.account_id,
        job_id=UUID("00000000-0000-0000-0000-000000000300"),
        status=ImportJobStatus.QUEUED,
        created_at=FIXED_TIME,
    )
    job.manifest_json = ["must-not-leak-object-key"]  # type: ignore[assignment]
    session.commit()

    response = client.get("/api/v1/imports")

    assert response.status_code == 422
    assert response.json()["code"] == "IMPORT_CONTRACT_INVALID"
    assert "must-not-leak-object-key" not in response.text


def _add_account(session: Session, *, email: str) -> Account:
    account = Account(
        id=uuid4(),
        email_normalized=email,
        password_hash="not-a-real-password-hash",
    )
    session.add(account)
    session.flush()
    return account


def _add_job(
    session: Session,
    *,
    account_id: UUID,
    job_id: UUID,
    status: ImportJobStatus,
    created_at: datetime,
    with_snapshot: bool = False,
) -> ImportJob:
    snapshot_id = uuid4()
    batch_id = uuid4()
    session.add(
        UploadBatch(
            id=batch_id,
            snapshot_id=snapshot_id,
            account_id=account_id,
            source_platform="1688",
            supplier_product_id="123456",
            idempotency_key=f"batch-{batch_id}",
            request_digest="b" * 64,
            status=UploadBatchStatus.CONFIRMED,
            item_count=1,
            total_byte_size=321,
            cleanup_after=created_at + timedelta(days=7),
            confirmed_at=created_at,
        )
    )

    source_product_id: UUID | None = None
    if with_snapshot:
        source_product_id = uuid4()
        session.add(
            SourceProduct(
                id=source_product_id,
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="123456",
                canonical_product_url="https://detail.1688.com/offer/123456.html",
                created_at=created_at,
                updated_at=created_at,
            )
        )
        session.add(
            CaptureSnapshot(
                id=snapshot_id,
                account_id=account_id,
                source_product_id=source_product_id,
                schema_version="1.1",
                semantic_digest="c" * 64,
                manifest_json=PERSISTED_MANIFEST,
                status=SnapshotStatus.CONFIRMED,
                first_captured_at=created_at,
                confirmed_at=created_at,
                created_at=created_at,
            )
        )

    is_retryable = status is ImportJobStatus.FAILED_RETRYABLE
    is_blocked = status is ImportJobStatus.FAILED_BLOCKED
    is_succeeded = status is ImportJobStatus.SUCCEEDED
    job = ImportJob(
        id=job_id,
        account_id=account_id,
        upload_batch_id=batch_id,
        idempotency_key=f"idempotency-secret-{job_id}",
        request_digest="d" * 64,
        manifest_schema_version="1.1",
        manifest_semantic_digest="e" * 64,
        manifest_json=PERSISTED_MANIFEST,
        status=status,
        snapshot_id=snapshot_id if is_succeeded else None,
        snapshot_reused=False if is_succeeded else None,
        attempt_count=2 if is_retryable else 0,
        next_retry_at=created_at + timedelta(minutes=5) if is_retryable else None,
        last_error_code="IMPORT_RETRY_EXHAUSTED" if is_retryable or is_blocked else None,
        completed_at=created_at if is_succeeded or is_blocked else None,
        created_at=created_at,
        updated_at=created_at,
    )
    session.add(job)
    session.flush()
    return job


def _add_transition(
    session: Session,
    *,
    job: ImportJob,
    target: ImportJobStatus,
    request_id: str,
    created_at: datetime,
) -> None:
    session.add(
        ImportJobTransition(
            id=uuid4(),
            account_id=job.account_id,
            import_job_id=job.id,
            from_status=ImportJobStatus.VALIDATING,
            to_status=target,
            reason_code="TEST_FAILURE",
            attempt_number=job.attempt_count,
            request_id=request_id,
            created_at=created_at,
        )
    )


@contextmanager
def _record_select_statements(engine: Engine) -> Iterator[list[str]]:
    statements: list[str] = []

    def record(
        _connection: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: bool,
    ) -> None:
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)
