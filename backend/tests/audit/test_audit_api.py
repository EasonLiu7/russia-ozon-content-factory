from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedPrincipal
from app.modules.accounts.models import Account
from app.modules.audit.models import AuditEvent


NOW = datetime(2026, 7, 27, 9, 0, tzinfo=UTC)
BEFORE_DIGEST = "a" * 64
AFTER_DIGEST = "b" * 64


def test_audit_api_requires_audit_read_capability(
    client: TestClient,
) -> None:
    response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "import_job", "entity_id": str(uuid4())},
    )

    assert response.status_code == 403
    assert response.json() == {
        "code": "CAPABILITY_REQUIRED",
        "message": "当前账号缺少所需能力",
    }


def test_audit_api_returns_only_current_actor_allowed_actions_and_fields(
    client: TestClient,
    session: Session,
    owner: AuthenticatedPrincipal,
) -> None:
    _authorize(client, owner)
    entity_id = uuid4()
    other_account = _add_account(session, email="other-audit@example.test")
    created_id = UUID("00000000-0000-0000-0000-000000000001")
    confirmed_id = UUID("00000000-0000-0000-0000-000000000002")
    _add_event(
        session,
        event_id=created_id,
        actor_id=owner.account_id,
        action="imports.job.created",
        entity_type="import_job",
        entity_id=entity_id,
        request_id="audit-created-request",
        before_digest=None,
        after_digest=AFTER_DIGEST,
        context={
            "status": "DRAFT",
            "import_job_id": str(entity_id),
            "upload_batch_id": str(uuid4()),
            "object_key": "private/path.jpg",
            "internal_exception": "database trace",
        },
        created_at=NOW,
    )
    _add_event(
        session,
        event_id=confirmed_id,
        actor_id=owner.account_id,
        action="imports.job.confirmed",
        entity_type="import_job",
        entity_id=entity_id,
        request_id="audit-confirmed-request",
        before_digest=BEFORE_DIGEST,
        after_digest=AFTER_DIGEST,
        context={
            "status": "QUEUED",
            "dispatch_generation": 1,
            "task_id": "must-not-leak",
            "object_path": "must-not-leak",
        },
        created_at=NOW + timedelta(seconds=1),
    )
    _add_event(
        session,
        actor_id=other_account.id,
        action="imports.job.confirmed",
        entity_type="import_job",
        entity_id=entity_id,
        request_id="other-actor-request",
        context={"status": "QUEUED", "dispatch_generation": 1},
        created_at=NOW + timedelta(seconds=4),
    )
    _add_event(
        session,
        actor_id=None,
        action="imports.job.succeeded",
        entity_type="import_job",
        entity_id=entity_id,
        request_id="system-actor-request",
        context={"snapshot_reused": False},
        created_at=NOW + timedelta(seconds=3),
    )
    _add_event(
        session,
        actor_id=owner.account_id,
        action="imports.job.internal_debug",
        entity_type="import_job",
        entity_id=entity_id,
        request_id="unknown-action-request",
        context={"internal_exception": "must-not-leak"},
        created_at=NOW + timedelta(seconds=2),
    )
    session.commit()

    response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "import_job", "entity_id": str(entity_id)},
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": str(confirmed_id),
                "action": "imports.job.confirmed",
                "entity_type": "import_job",
                "entity_id": str(entity_id),
                "request_id": "audit-confirmed-request",
                "before_digest": BEFORE_DIGEST,
                "after_digest": AFTER_DIGEST,
                "context": {"status": "QUEUED", "dispatch_generation": 1},
                "created_at": "2026-07-27T09:00:01Z",
            },
            {
                "id": str(created_id),
                "action": "imports.job.created",
                "entity_type": "import_job",
                "entity_id": str(entity_id),
                "request_id": "audit-created-request",
                "before_digest": None,
                "after_digest": AFTER_DIGEST,
                "context": {"status": "DRAFT"},
                "created_at": "2026-07-27T09:00:00Z",
            },
        ],
        "next_cursor": None,
    }
    serialized = response.text
    for forbidden in (
        "actor_id",
        "other-actor-request",
        "system-actor-request",
        "unknown-action-request",
        "object_key",
        "object_path",
        "private/path.jpg",
        "internal_exception",
        "database trace",
        "task_id",
        "upload_batch_id",
        "import_job_id",
    ):
        assert forbidden not in serialized


def test_audit_api_projects_production_context_with_nested_allowlist(
    client: TestClient,
    session: Session,
    owner: AuthenticatedPrincipal,
) -> None:
    _authorize(client, owner)
    sku_id = uuid4()
    event_id = uuid4()
    _add_event(
        session,
        event_id=event_id,
        actor_id=owner.account_id,
        action="production.config.updated",
        entity_type="sku_production_config",
        entity_id=sku_id,
        request_id="production-config-request",
        before_digest=BEFORE_DIGEST,
        after_digest=AFTER_DIGEST,
        context={
            "previous_selection_status": "PENDING",
            "selection_status": "SELECTED",
            "previous_version": 0,
            "version": 1,
            "quantities": {
                "main": 1,
                "scene": 2,
                "benefit": 3,
                "dimension": 4,
                "usage": 5,
                "package": 6,
                "comparison": 7,
                "object_key": "nested-must-not-leak",
            },
            "quantities_cleared": False,
            "dimension_evidence_snapshot_id": str(uuid4()),
            "dimension_evidence_digest": "c" * 64,
            "object_path": "must-not-leak",
            "internal_exception": "must-not-leak",
        },
        created_at=NOW,
    )
    session.commit()

    response = client.get(
        "/api/v1/audit-events",
        params={
            "entity_type": "sku_production_config",
            "entity_id": str(sku_id),
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": str(event_id),
                "action": "production.config.updated",
                "entity_type": "sku_production_config",
                "entity_id": str(sku_id),
                "request_id": "production-config-request",
                "before_digest": BEFORE_DIGEST,
                "after_digest": AFTER_DIGEST,
                "context": {
                    "previous_selection_status": "PENDING",
                    "selection_status": "SELECTED",
                    "previous_version": 0,
                    "version": 1,
                    "quantities": {
                        "main": 1,
                        "scene": 2,
                        "benefit": 3,
                        "dimension": 4,
                        "usage": 5,
                        "package": 6,
                        "comparison": 7,
                    },
                    "quantities_cleared": False,
                },
                "created_at": "2026-07-27T09:00:00Z",
            }
        ],
        "next_cursor": None,
    }
    serialized = response.text
    for forbidden in (
        "object_key",
        "object_path",
        "internal_exception",
        "dimension_evidence_snapshot_id",
        "dimension_evidence_digest",
        "nested-must-not-leak",
    ):
        assert forbidden not in serialized


def test_audit_api_drops_invalid_values_even_when_key_is_allowlisted(
    client: TestClient,
    session: Session,
    owner: AuthenticatedPrincipal,
) -> None:
    _authorize(client, owner)
    entity_id = uuid4()
    event_id = uuid4()
    _add_event(
        session,
        event_id=event_id,
        actor_id=owner.account_id,
        action="imports.job.created",
        entity_type="import_job",
        entity_id=entity_id,
        request_id="malformed-context-request",
        context={"status": "C:/private/object/path.jpg"},
        created_at=NOW,
    )
    session.commit()

    response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "import_job", "entity_id": str(entity_id)},
    )

    assert response.status_code == 200
    assert response.json()["items"][0]["context"] == {}
    assert "private/object/path.jpg" not in response.text


def test_audit_api_empty_results_are_indistinguishable_and_do_not_probe_entities(
    client: TestClient,
    session: Session,
    owner: AuthenticatedPrincipal,
) -> None:
    _authorize(client, owner)
    other_account = _add_account(session, email="isolated-audit@example.test")
    cross_account_id = uuid4()
    system_only_id = uuid4()
    no_event_id = uuid4()
    nonexistent_id = uuid4()
    _add_event(
        session,
        actor_id=other_account.id,
        action="imports.job.created",
        entity_type="import_job",
        entity_id=cross_account_id,
        request_id="cross-account-request",
        context={"status": "DRAFT"},
        created_at=NOW,
    )
    _add_event(
        session,
        actor_id=None,
        action="imports.job.succeeded",
        entity_type="import_job",
        entity_id=system_only_id,
        request_id="system-only-request",
        context={"snapshot_reused": False},
        created_at=NOW,
    )
    session.commit()
    statements: list[str] = []
    engine = session.get_bind()

    def capture_sql(
        _conn: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: object,
    ) -> None:
        statements.append(statement.casefold())

    event.listen(engine, "before_cursor_execute", capture_sql)
    try:
        bodies = [
            client.get(
                "/api/v1/audit-events",
                params={"entity_type": "import_job", "entity_id": str(entity_id)},
            ).json()
            for entity_id in (
                nonexistent_id,
                cross_account_id,
                no_event_id,
                system_only_id,
            )
        ]
    finally:
        event.remove(engine, "before_cursor_execute", capture_sql)

    assert bodies == [{"items": [], "next_cursor": None}] * 4
    assert statements
    assert all("audit_events" in statement for statement in statements)
    for forbidden_table in (
        "import_jobs",
        "sku_production_configs",
        "skus",
        "source_products",
    ):
        assert all(forbidden_table not in statement for statement in statements)


def test_audit_api_uses_stable_scoped_cursor_and_rejects_invalid_parameters(
    client: TestClient,
    session: Session,
    owner: AuthenticatedPrincipal,
) -> None:
    _authorize(client, owner)
    entity_id = uuid4()
    other_entity_id = uuid4()
    higher_id = UUID("00000000-0000-0000-0000-000000000002")
    lower_id = UUID("00000000-0000-0000-0000-000000000001")
    for event_id in (lower_id, higher_id):
        _add_event(
            session,
            event_id=event_id,
            actor_id=owner.account_id,
            action="imports.job.created",
            entity_type="import_job",
            entity_id=entity_id,
            request_id=f"request-{event_id}",
            context={"status": "DRAFT"},
            created_at=NOW,
        )
    session.commit()
    before_count = session.scalar(select(func.count()).select_from(AuditEvent))

    first = client.get(
        "/api/v1/audit-events",
        params={
            "entity_type": "import_job",
            "entity_id": str(entity_id),
            "limit": 1,
        },
    )
    assert first.status_code == 200
    assert [item["id"] for item in first.json()["items"]] == [str(higher_id)]
    cursor = first.json()["next_cursor"]
    assert cursor

    second = client.get(
        "/api/v1/audit-events",
        params={
            "entity_type": "import_job",
            "entity_id": str(entity_id),
            "limit": 1,
            "cursor": cursor,
        },
    )
    assert second.status_code == 200
    assert [item["id"] for item in second.json()["items"]] == [str(lower_id)]
    assert second.json()["next_cursor"] is None

    changed_scope = client.get(
        "/api/v1/audit-events",
        params={
            "entity_type": "import_job",
            "entity_id": str(other_entity_id),
            "limit": 1,
            "cursor": cursor,
        },
    )
    assert changed_scope.status_code == 422

    for invalid_params in (
        {"entity_type": "account", "entity_id": str(entity_id)},
        {"entity_type": "import_job", "entity_id": "not-a-uuid"},
        {"entity_type": "import_job", "entity_id": str(entity_id), "cursor": "%%%"},
        {"entity_type": "import_job", "entity_id": str(entity_id), "limit": 0},
        {"entity_type": "import_job", "entity_id": str(entity_id), "limit": 101},
    ):
        response = client.get("/api/v1/audit-events", params=invalid_params)
        assert response.status_code == 422

    after_count = session.scalar(select(func.count()).select_from(AuditEvent))
    assert after_count == before_count


def _authorize(client: TestClient, owner: AuthenticatedPrincipal) -> None:
    client.app.state.test_principal = AuthenticatedPrincipal(
        account_id=owner.account_id,
        email_normalized=owner.email_normalized,
        roles=owner.roles,
        capabilities=owner.capabilities | {"audit:read"},
    )


def _add_account(session: Session, *, email: str) -> Account:
    account = Account(
        id=uuid4(),
        email_normalized=email,
        password_hash="not-a-real-password-hash",
    )
    session.add(account)
    session.flush()
    return account


def _add_event(
    session: Session,
    *,
    actor_id: UUID | None,
    action: str,
    entity_type: str,
    entity_id: UUID,
    request_id: str,
    context: dict[str, object],
    created_at: datetime,
    event_id: UUID | None = None,
    before_digest: str | None = None,
    after_digest: str | None = None,
) -> AuditEvent:
    value = AuditEvent(
        id=event_id or uuid4(),
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        request_id=request_id,
        before_digest=before_digest,
        after_digest=after_digest,
        context=context,
        created_at=created_at,
    )
    session.add(value)
    session.flush()
    return value
