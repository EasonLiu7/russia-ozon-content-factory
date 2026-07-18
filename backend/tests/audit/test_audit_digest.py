from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import (
    AuditEventDraft,
    AuditService,
    SecretFieldDetected,
    canonical_digest,
)


def test_digest_is_stable_for_key_order() -> None:
    assert canonical_digest({"b": 2, "a": 1}) == canonical_digest({"a": 1, "b": 2})


def test_digest_changes_when_value_changes() -> None:
    assert canonical_digest({"a": 1}) != canonical_digest({"a": 2})


def test_append_adds_audit_event_without_committing() -> None:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[Account.__table__, AuditEvent.__table__])
    commits = 0
    flushes = 0

    def count_commit(*_: object) -> None:
        nonlocal commits
        commits += 1

    def count_flush(*_: object) -> None:
        nonlocal flushes
        flushes += 1

    with Session(engine) as session:
        event.listen(session, "after_commit", count_commit)
        event.listen(session, "before_flush", count_flush)
        draft = AuditEventDraft(
            actor_id=uuid4(),
            action="account.initialized",
            entity_type="account",
            entity_id="account-1",
            request_id="request-1",
            before=None,
            after={"roles": ["operator", "reviewer", "publisher"]},
            context={"source": "cli"},
        )

        audit_event = AuditService().append(session, draft)

        assert audit_event in session.new
        assert commits == 0
        assert flushes == 0

    Base.metadata.drop_all(engine, tables=[AuditEvent.__table__, Account.__table__])
    engine.dispose()


def test_append_rejects_context_larger_than_16_kib() -> None:
    draft = AuditEventDraft(
        actor_id=None,
        action="account.initialized",
        entity_type="account",
        entity_id="account-1",
        request_id="request-1",
        before=None,
        after=None,
        context={"payload": "x" * 16_384},
    )

    with Session() as session, pytest.raises(ValueError, match="maximum byte size"):
        AuditService().append(session, draft)


@pytest.mark.parametrize(
    "context",
    [
        {"nested": {"cookie": "redacted"}},
        {"payload": "x" * 16_384},
    ],
    ids=["sensitive", "oversized"],
)
def test_direct_orm_add_rejects_unsafe_context_on_flush(context: dict[str, object]) -> None:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[Account.__table__, AuditEvent.__table__])

    with Session(engine) as session:
        session.add(
            AuditEvent(
                actor_id=None,
                action="account.initialized",
                entity_type="account",
                entity_id="account-1",
                request_id="request-1",
                context=context,
            )
        )

        with pytest.raises((SecretFieldDetected, ValueError)):
            session.flush()

    Base.metadata.drop_all(engine, tables=[AuditEvent.__table__, Account.__table__])
    engine.dispose()


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("before_digest", "too-short"),
        ("after_digest", "A" * 64),
        ("before_digest", "g" * 64),
    ],
    ids=["short", "uppercase", "non-hex"],
)
def test_direct_orm_add_rejects_malformed_digest_on_flush(field_name: str, value: str) -> None:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[Account.__table__, AuditEvent.__table__])

    with Session(engine) as session:
        event_value = AuditEvent(
            actor_id=None,
            action="account.initialized",
            entity_type="account",
            entity_id="account-1",
            request_id="request-1",
            context={"source": "test"},
        )
        setattr(event_value, field_name, value)
        session.add(event_value)

        with pytest.raises(ValueError, match="digest"):
            session.flush()

    Base.metadata.drop_all(engine, tables=[AuditEvent.__table__, Account.__table__])
    engine.dispose()


def test_direct_orm_add_accepts_canonical_digests_on_flush() -> None:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[Account.__table__, AuditEvent.__table__])

    with Session(engine) as session:
        event_value = AuditEvent(
            actor_id=None,
            action="account.initialized",
            entity_type="account",
            entity_id="account-1",
            request_id="request-1",
            before_digest=canonical_digest({"before": 1}),
            after_digest=canonical_digest({"after": 2}),
            context={"source": "test"},
        )
        session.add(event_value)
        session.flush()

        assert event_value.id is not None

    Base.metadata.drop_all(engine, tables=[AuditEvent.__table__, Account.__table__])
    engine.dispose()
