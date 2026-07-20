from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.catalog.models import (
    Asset,
    CaptureSnapshot,
    CatalogCorrection,
    SnapshotSku,
    SnapshotSkuAsset,
    Sku,
    SkuIdentityCandidate,
    SourceProduct,
)
from app.modules.catalog.repository import CatalogRepository
from app.modules.catalog.service import (
    AppendCorrection,
    CatalogCorrectionService,
    CatalogServiceError,
)
from app.modules.catalog.types import (
    AssetKind,
    CandidateStatus,
    CatalogErrorCode,
    CorrectionDecisionType,
    MappingSource,
    SkuIdentityKind,
    SkuLifecycleStatus,
    SnapshotStatus,
)


@pytest.fixture()
def correction_database() -> tuple[sessionmaker[Session], dict[str, UUID]]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    ids = {
        name: uuid4()
        for name in (
            "account", "product", "snapshot", "sku", "related", "asset",
            "other_product", "other_snapshot", "other_sku", "other_asset",
            "other_correction",
        )
    }
    with factory.begin() as session:
        session.add(
            Account(
                id=ids["account"],
                email_normalized=f"correction-{ids['account']}@test",
                password_hash="x",
            )
        )
        session.add(
            SourceProduct(
                id=ids["product"], account_id=ids["account"], source_platform="1688",
                supplier_product_id="p-1",
                canonical_product_url="https://detail.1688.com/offer/p-1.html",
            )
        )
        session.add(
            SourceProduct(
                id=ids["other_product"], account_id=ids["account"],
                source_platform="1688", supplier_product_id="p-2",
                canonical_product_url="https://detail.1688.com/offer/p-2.html",
            )
        )
        session.add(
            CaptureSnapshot(
                id=ids["snapshot"], account_id=ids["account"],
                source_product_id=ids["product"], schema_version="1.1",
                semantic_digest="a" * 64, manifest_json={}, status=SnapshotStatus.CONFIRMED,
                first_captured_at=datetime(2026, 7, 20, tzinfo=UTC),
                confirmed_at=datetime(2026, 7, 20, tzinfo=UTC),
            )
        )
        session.add(
            CaptureSnapshot(
                id=ids["other_snapshot"], account_id=ids["account"],
                source_product_id=ids["other_product"], schema_version="1.1",
                semantic_digest="d" * 64, manifest_json={}, status=SnapshotStatus.CONFIRMED,
                first_captured_at=datetime(2026, 7, 20, tzinfo=UTC),
                confirmed_at=datetime(2026, 7, 20, tzinfo=UTC),
            )
        )
        for key in ("sku", "related"):
            session.add(
                Sku(
                    id=ids[key], account_id=ids["account"],
                    source_product_id=ids["product"], supplier_sku_id=key,
                    identity_kind=SkuIdentityKind.SUPPLIER_ID, identity_value=key,
                    identity_needs_review=False, lifecycle_status=SkuLifecycleStatus.ACTIVE,
                )
            )
        session.add(
            Sku(
                id=ids["other_sku"], account_id=ids["account"],
                source_product_id=ids["other_product"], supplier_sku_id="other",
                identity_kind=SkuIdentityKind.SUPPLIER_ID, identity_value="other",
                identity_needs_review=False, lifecycle_status=SkuLifecycleStatus.ACTIVE,
            )
        )
        session.add(
            Asset(
                id=ids["asset"], account_id=ids["account"], snapshot_id=ids["snapshot"],
                upload_item_id=uuid4(), client_id="asset-1", kind=AssetKind.SKU_IMAGE,
                object_key="object/asset", sha256_hex="b" * 64,
                content_type="image/jpeg", byte_size=1,
            )
        )
        session.add(
            Asset(
                id=ids["other_asset"], account_id=ids["account"],
                snapshot_id=ids["other_snapshot"], upload_item_id=uuid4(),
                client_id="asset-other", kind=AssetKind.PRODUCT_IMAGE,
                object_key="object/other", sha256_hex="e" * 64,
                content_type="image/jpeg", byte_size=1,
            )
        )
        snapshot_sku_id = uuid4()
        session.add(
            SnapshotSku(
                id=snapshot_sku_id, account_id=ids["account"],
                source_product_id=ids["product"], snapshot_id=ids["snapshot"],
                sku_id=ids["sku"], supplier_sku_id_observed="sku",
                attributes_json=[], attributes_digest="c" * 64,
            )
        )
        session.add(
            SnapshotSkuAsset(
                account_id=ids["account"], snapshot_id=ids["snapshot"],
                snapshot_sku_id=snapshot_sku_id, asset_id=ids["asset"],
                mapping_source=MappingSource.INFERRED_CANDIDATE,
                confidence=0, evidence_json={}, is_effective_by_source=False,
            )
        )
        session.add(
            CatalogCorrection(
                id=ids["other_correction"], account_id=ids["account"],
                source_product_id=ids["other_product"], snapshot_id=ids["other_snapshot"],
                decision_type=CorrectionDecisionType.ASSET_INCLUDE, sku_id=None,
                asset_id=ids["other_asset"], related_sku_id=None, payload_json={},
                reason="other", supersedes_id=None, actor_account_id=ids["account"],
                request_id="other-request", before_digest="1" * 64,
                after_digest="2" * 64, event_order=1,
            )
        )
    try:
        yield factory, ids
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def _command(
    ids: dict[str, UUID],
    decision: CorrectionDecisionType = CorrectionDecisionType.ASSET_INCLUDE,
    *,
    sku_id: UUID | None = None,
    asset_id: UUID | None = None,
    related_sku_id: UUID | None = None,
    payload: dict[str, object] | None = None,
    reason: str = "人工确认适用",
    supersedes_id: UUID | None = None,
    expected_row_version: int | None = None,
) -> AppendCorrection:
    return AppendCorrection(
        source_product_id=ids["product"], snapshot_id=ids["snapshot"],
        decision_type=decision, sku_id=sku_id, asset_id=asset_id,
        related_sku_id=related_sku_id, payload=payload or {}, reason=reason,
        supersedes_id=supersedes_id,
        expected_row_version=expected_row_version,
    )


def _service(factory: sessionmaker[Session]) -> CatalogCorrectionService:
    return CatalogCorrectionService(
        factory,
        audit_service=AuditService(),
        clock=lambda: datetime(2026, 7, 20, 1, tzinfo=UTC),
    )


def _add_pending_identity_candidate(
    factory: sessionmaker[Session],
    ids: dict[str, UUID],
    *,
    candidate_sku_id: UUID | None = None,
    existing_sku_id: UUID | None = None,
) -> UUID:
    candidate = SkuIdentityCandidate(
        id=uuid4(),
        account_id=ids["account"],
        source_product_id=ids["product"],
        snapshot_id=ids["snapshot"],
        candidate_sku_id=candidate_sku_id or ids["sku"],
        existing_sku_id=existing_sku_id or ids["related"],
        reason="需要人工确认",
        confidence=1,
        evidence_json={},
        status=CandidateStatus.PENDING,
    )
    with factory.begin() as session:
        session.add(candidate)
    return candidate.id


def _add_sku(factory: sessionmaker[Session], ids: dict[str, UUID]) -> UUID:
    sku_id = uuid4()
    with factory.begin() as session:
        session.add(
            Sku(
                id=sku_id,
                account_id=ids["account"],
                source_product_id=ids["product"],
                supplier_sku_id=str(sku_id),
                identity_kind=SkuIdentityKind.SUPPLIER_ID,
                identity_value=str(sku_id),
                identity_needs_review=False,
                lifecycle_status=SkuLifecycleStatus.ACTIVE,
            )
        )
    return sku_id


def test_append_adds_correction_and_redacted_audit_without_mutating_source_facts(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    payload: dict[str, object] = {}
    original_payload = deepcopy(payload)

    correction = _service(factory).append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-1",
        command=_command(ids, sku_id=ids["sku"], asset_id=ids["asset"], payload=payload),
    )

    assert payload == original_payload
    with factory() as session:
        assert session.scalar(
            select(func.count()).select_from(CatalogCorrection).where(
                CatalogCorrection.source_product_id == ids["product"]
            )
        ) == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 1
        asset = session.get(Asset, ids["asset"])
        mapping = session.scalar(select(SnapshotSkuAsset))
        snapshot_sku = session.scalar(select(SnapshotSku))
        audit = session.scalar(select(AuditEvent))
        assert asset is not None and asset.kind is AssetKind.SKU_IMAGE
        assert mapping is not None and mapping.mapping_source is MappingSource.INFERRED_CANDIDATE
        assert snapshot_sku is not None and snapshot_sku.attributes_digest == "c" * 64
        assert audit is not None
        assert audit.action == "catalog.correction.appended"
        assert audit.entity_type == "catalog_correction"
        assert audit.before_digest == correction.before_digest
        assert audit.after_digest == correction.after_digest
        assert audit.context == {
            "decision_type": CorrectionDecisionType.ASSET_INCLUDE.value,
            "source_product_id": str(ids["product"]),
            "snapshot_id": str(ids["snapshot"]),
            "sku_id": str(ids["sku"]),
            "asset_id": str(ids["asset"]),
            "related_sku_id": None,
            "supersedes_id": None,
        }
        assert "人工确认适用" not in str(audit.context)


def test_append_return_value_remains_readable_with_default_expire_on_commit(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    strict_factory = sessionmaker(bind=factory.kw["bind"])

    correction = CatalogCorrectionService(strict_factory).append(
        account_id=ids["account"],
        actor_account_id=ids["account"],
        request_id="request-detached",
        command=_command(ids, asset_id=ids["asset"]),
    )

    assert correction.account_id == ids["account"]
    assert correction.decision_type is CorrectionDecisionType.ASSET_INCLUDE


def test_mapping_confirm_decides_the_exact_pending_directed_candidate(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    candidate_id = _add_pending_identity_candidate(factory, ids)

    _service(factory).append(
        account_id=ids["account"],
        actor_account_id=ids["account"],
        request_id="request-confirm-candidate",
        command=_command(
            ids,
            CorrectionDecisionType.SKU_MAPPING_CONFIRM,
            sku_id=ids["sku"],
            related_sku_id=ids["related"],
        ),
    )

    with factory() as session:
        candidate = session.get(SkuIdentityCandidate, candidate_id)
        assert candidate is not None
        assert candidate.status is CandidateStatus.CONFIRMED_SAME
        assert candidate.decided_by_account_id == ids["account"]
        assert candidate.decided_at == datetime(2026, 7, 20, 1, tzinfo=UTC).replace(tzinfo=None)


def test_mapping_reject_marks_the_exact_pending_candidate_different(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    candidate_id = _add_pending_identity_candidate(factory, ids)

    _service(factory).append(
        account_id=ids["account"],
        actor_account_id=ids["account"],
        request_id="request-reject-candidate",
        command=_command(
            ids,
            CorrectionDecisionType.SKU_MAPPING_REJECT,
            sku_id=ids["sku"],
            related_sku_id=ids["related"],
        ),
    )

    with factory() as session:
        candidate = session.get(SkuIdentityCandidate, candidate_id)
        assert candidate is not None
        assert candidate.status is CandidateStatus.CONFIRMED_DIFFERENT


def test_mapping_confirm_blocks_second_outgoing_edge_and_cycle(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    third_sku_id = _add_sku(factory, ids)
    _add_pending_identity_candidate(factory, ids)
    _add_pending_identity_candidate(
        factory, ids, candidate_sku_id=ids["sku"], existing_sku_id=third_sku_id
    )
    _add_pending_identity_candidate(
        factory, ids, candidate_sku_id=ids["related"], existing_sku_id=ids["sku"]
    )
    service = _service(factory)
    service.append(
        account_id=ids["account"],
        actor_account_id=ids["account"],
        request_id="request-first-edge",
        command=_command(
            ids,
            CorrectionDecisionType.SKU_MAPPING_CONFIRM,
            sku_id=ids["sku"],
            related_sku_id=ids["related"],
        ),
    )

    for request_id, sku_id, related_sku_id in (
        ("request-second-outgoing", ids["sku"], third_sku_id),
        ("request-cycle", ids["related"], ids["sku"]),
    ):
        with pytest.raises(CatalogServiceError) as raised:
            service.append(
                account_id=ids["account"],
                actor_account_id=ids["account"],
                request_id=request_id,
                command=_command(
                    ids,
                    CorrectionDecisionType.SKU_MAPPING_CONFIRM,
                    sku_id=sku_id,
                    related_sku_id=related_sku_id,
                ),
            )
        assert raised.value.code is CatalogErrorCode.CONTRACT_INVALID


def test_revoking_mapping_confirm_restores_its_candidate_to_pending(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    candidate_id = _add_pending_identity_candidate(factory, ids)
    service = _service(factory)
    confirmation = service.append(
        account_id=ids["account"],
        actor_account_id=ids["account"],
        request_id="request-confirm-for-revoke",
        command=_command(
            ids,
            CorrectionDecisionType.SKU_MAPPING_CONFIRM,
            sku_id=ids["sku"],
            related_sku_id=ids["related"],
        ),
    )

    service.append(
        account_id=ids["account"],
        actor_account_id=ids["account"],
        request_id="request-revoke-confirm",
        command=_command(
            ids,
            CorrectionDecisionType.CORRECTION_REVOKE,
            supersedes_id=confirmation.id,
            reason="撤销映射确认",
        ),
    )

    with factory() as session:
        candidate = session.get(SkuIdentityCandidate, candidate_id)
        assert candidate is not None
        assert candidate.status is CandidateStatus.PENDING
        assert candidate.decided_by_account_id is None
        assert candidate.decided_at is None


def test_mapping_audit_uses_the_bounded_candidate_edge_descriptor(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    class CapturingAuditService(AuditService):
        before: object | None = None
        after: object | None = None

        def append(self, session: Session, draft: AuditEventDraft) -> AuditEvent:
            self.before = draft.before
            self.after = draft.after
            return super().append(session, draft)

    factory, ids = correction_database
    _add_pending_identity_candidate(factory, ids)
    audit = CapturingAuditService()
    CatalogCorrectionService(
        factory, audit_service=audit, clock=lambda: datetime(2026, 7, 20, 1, tzinfo=UTC)
    ).append(
        account_id=ids["account"],
        actor_account_id=ids["account"],
        request_id="request-mapping-audit",
        command=_command(
            ids,
            CorrectionDecisionType.SKU_MAPPING_CONFIRM,
            sku_id=ids["sku"],
            related_sku_id=ids["related"],
        ),
    )

    expected_pair = {
        "candidate_sku_id": str(ids["sku"]),
        "existing_sku_id": str(ids["related"]),
    }
    assert audit.before == {
        "version": 1,
        "kind": "sku_mapping_candidate",
        "candidate": {**expected_pair, "status": CandidateStatus.PENDING.value},
        "effective_edge": None,
    }
    assert audit.after == {
        "version": 1,
        "kind": "sku_mapping_candidate",
        "candidate": {**expected_pair, "status": CandidateStatus.CONFIRMED_SAME.value},
        "effective_edge": expected_pair,
    }


def test_asset_include_audit_is_bounded_for_exactly_101_effective_pairs(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    class CapturingAuditService(AuditService):
        before: object | None = None
        after: object | None = None

        def append(self, session: Session, draft: AuditEventDraft) -> AuditEvent:
            self.before = draft.before
            self.after = draft.after
            return super().append(session, draft)

    factory, ids = correction_database
    with factory.begin() as session:
        for index in range(100):
            sku_id = uuid4()
            session.add(
                Sku(
                    id=sku_id,
                    account_id=ids["account"],
                    source_product_id=ids["product"],
                    supplier_sku_id=f"bounded-{index}",
                    identity_kind=SkuIdentityKind.SUPPLIER_ID,
                    identity_value=f"bounded-{index}",
                    identity_needs_review=False,
                    lifecycle_status=SkuLifecycleStatus.ACTIVE,
                )
            )
            session.add(
                SnapshotSku(
                    id=uuid4(),
                    account_id=ids["account"],
                    source_product_id=ids["product"],
                    snapshot_id=ids["snapshot"],
                    sku_id=sku_id,
                    supplier_sku_id_observed=f"bounded-{index}",
                    attributes_json=[],
                    attributes_digest=f"{index:064x}",
                )
            )

    audit = CapturingAuditService()
    CatalogCorrectionService(factory, audit_service=audit).append(
        account_id=ids["account"],
        actor_account_id=ids["account"],
        request_id="request-bounded-101",
        command=_command(ids, asset_id=ids["asset"]),
    )

    assert audit.before == {
        "version": 1,
        "kind": "asset_applicability",
        "scope": {
            "source_product_id": str(ids["product"]),
            "snapshot_id": str(ids["snapshot"]),
        },
        "decision_target": {
            "decision_type": CorrectionDecisionType.ASSET_INCLUDE.value,
            "asset_id": str(ids["asset"]),
            "sku_id": None,
        },
        "pair_count": 101,
        "effective_pair_count": 0,
        "effective_digest": audit.before["effective_digest"],
        "target_pair_count": 101,
        "target_effective_pair_count": 0,
        "target_effective_digest": audit.before["target_effective_digest"],
    }
    assert isinstance(audit.after, dict)
    assert audit.after["pair_count"] == 101
    assert audit.after["effective_pair_count"] == 101
    assert audit.after["target_effective_pair_count"] == 101
    assert all(not isinstance(value, list) for value in audit.after.values())


def test_asset_include_audit_streams_a_deterministic_10000_pair_digest(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    class CapturingAuditService(AuditService):
        received: list[object]

        def __init__(self) -> None:
            super().__init__()
            self.received = []

        def append(self, session: Session, draft: AuditEventDraft) -> AuditEvent:
            self.received.extend((draft.before, draft.after))
            return super().append(session, draft)

    factory, ids = correction_database
    with factory.begin() as session:
        for index in range(99):
            sku_id = uuid4()
            session.add(
                Sku(
                    id=sku_id,
                    account_id=ids["account"],
                    source_product_id=ids["product"],
                    supplier_sku_id=f"large-sku-{index}",
                    identity_kind=SkuIdentityKind.SUPPLIER_ID,
                    identity_value=f"large-sku-{index}",
                    identity_needs_review=False,
                    lifecycle_status=SkuLifecycleStatus.ACTIVE,
                )
            )
            session.add(
                SnapshotSku(
                    id=uuid4(),
                    account_id=ids["account"],
                    source_product_id=ids["product"],
                    snapshot_id=ids["snapshot"],
                    sku_id=sku_id,
                    supplier_sku_id_observed=f"large-sku-{index}",
                    attributes_json=[],
                    attributes_digest=f"{index + 100:064x}",
                )
            )
        for index in range(99):
            session.add(
                Asset(
                    id=uuid4(),
                    account_id=ids["account"],
                    snapshot_id=ids["snapshot"],
                    upload_item_id=uuid4(),
                    client_id=f"large-asset-{index}",
                    kind=AssetKind.SKU_IMAGE,
                    object_key=f"object/large-{index}",
                    sha256_hex=f"{index + 100:064x}",
                    content_type="image/jpeg",
                    byte_size=1,
                )
            )

    audit = CapturingAuditService()
    service = CatalogCorrectionService(factory, audit_service=audit)
    service.append(
        account_id=ids["account"],
        actor_account_id=ids["account"],
        request_id="request-bounded-10000",
        command=_command(ids, asset_id=ids["asset"]),
    )

    assert len(audit.received) == 2
    for descriptor in audit.received:
        assert isinstance(descriptor, dict)
        assert descriptor["pair_count"] == 10_000
        assert all(not isinstance(value, list) for value in descriptor.values())
    after = audit.received[1]
    assert isinstance(after, dict)
    assert after["target_pair_count"] == 100
    assert after["target_effective_pair_count"] == 100

    with factory() as session:
        kwargs = {
            "account_id": ids["account"],
            "source_product_id": ids["product"],
            "snapshot_id": ids["snapshot"],
            "snapshot_skus": list(session.scalars(select(SnapshotSku).where(
                SnapshotSku.snapshot_id == ids["snapshot"]
            ))),
            "assets": list(session.scalars(select(Asset).where(
                Asset.snapshot_id == ids["snapshot"]
            ))),
            "mappings": list(session.scalars(select(SnapshotSkuAsset).where(
                SnapshotSkuAsset.snapshot_id == ids["snapshot"]
            ))),
            "corrections": list(session.scalars(select(CatalogCorrection).where(
                CatalogCorrection.snapshot_id == ids["snapshot"]
            ))),
            "target": {
                "decision_type": CorrectionDecisionType.ASSET_INCLUDE.value,
                "asset_id": str(ids["asset"]),
                "sku_id": None,
            },
        }
        first = service._asset_applicability_audit_descriptor(**kwargs)
        second = service._asset_applicability_audit_descriptor(**kwargs)
    assert first == second == after


def test_mapping_candidate_update_rolls_back_when_audit_append_fails(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    class FailingAuditService(AuditService):
        def append(self, session: Session, draft: AuditEventDraft) -> AuditEvent:
            raise RuntimeError("audit unavailable")

    factory, ids = correction_database
    candidate_id = _add_pending_identity_candidate(factory, ids)

    with pytest.raises(RuntimeError, match="audit unavailable"):
        CatalogCorrectionService(factory, audit_service=FailingAuditService()).append(
            account_id=ids["account"],
            actor_account_id=ids["account"],
            request_id="request-rollback-mapping",
            command=_command(
                ids,
                CorrectionDecisionType.SKU_MAPPING_CONFIRM,
                sku_id=ids["sku"],
                related_sku_id=ids["related"],
            ),
        )

    with factory() as session:
        candidate = session.get(SkuIdentityCandidate, candidate_id)
        assert candidate is not None and candidate.status is CandidateStatus.PENDING
        assert session.scalar(
            select(func.count()).select_from(CatalogCorrection).where(
                CatalogCorrection.source_product_id == ids["product"]
            )
        ) == 0


def test_sqlite_assigns_transaction_local_event_order_and_database_created_at(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    service = CatalogCorrectionService(
        factory,
        audit_service=AuditService(),
        clock=lambda: datetime(2001, 1, 1, tzinfo=UTC),
    )

    first = service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-order-one", command=_command(ids, asset_id=ids["asset"]),
    )
    second = service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-order-two", command=_command(ids, asset_id=ids["asset"]),
    )

    assert (first.event_order, second.event_order) == (2, 3)
    assert first.created_at.year != 2001


def test_status_change_with_matching_version_updates_sku_once_and_preserves_snapshot(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        sku.last_seen_snapshot_id = ids["snapshot"]

    _service(factory).append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-status-cas",
        command=_command(
            ids,
            CorrectionDecisionType.SKU_STATUS_CHANGE,
            sku_id=ids["sku"],
            payload={"status": "REVIEW_REQUIRED"},
            expected_row_version=1,
        ),
    )

    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        assert sku.lifecycle_status is SkuLifecycleStatus.REVIEW_REQUIRED
        assert sku.row_version == 2
        assert sku.last_seen_snapshot_id == ids["snapshot"]
        correction = session.scalar(
            select(CatalogCorrection).where(
                CatalogCorrection.request_id == "request-status-cas"
            )
        )
        assert correction is not None
        assert correction.payload_json == {
            "status": "REVIEW_REQUIRED",
            "previous_status": "ACTIVE",
            "applied_row_version": 2,
        }


def test_status_change_with_stale_version_rolls_back_everything(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database

    with pytest.raises(CatalogServiceError) as raised:
        _service(factory).append(
            account_id=ids["account"], actor_account_id=ids["account"],
            request_id="request-status-stale",
            command=_command(
                ids,
                CorrectionDecisionType.SKU_STATUS_CHANGE,
                sku_id=ids["sku"],
                payload={"status": "REVIEW_REQUIRED"},
                expected_row_version=0,
            ),
        )

    assert raised.value.code is CatalogErrorCode.VERSION_CONFLICT
    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        assert sku.lifecycle_status is SkuLifecycleStatus.ACTIVE
        assert sku.row_version == 1
        assert session.scalar(select(func.count()).select_from(CatalogCorrection)) == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 0


def test_revoking_latest_status_change_restores_effective_state_once(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        sku.last_seen_snapshot_id = ids["snapshot"]
    service = _service(factory)
    decision = service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-status-latest",
        command=_command(
            ids,
            CorrectionDecisionType.SKU_STATUS_CHANGE,
            sku_id=ids["sku"],
            payload={"status": "REVIEW_REQUIRED"},
            expected_row_version=1,
        ),
    )

    service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-revoke-latest-status",
        command=_command(
            ids,
            CorrectionDecisionType.CORRECTION_REVOKE,
            supersedes_id=decision.id,
            reason="撤销状态决定",
        ),
    )

    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        assert sku.lifecycle_status is SkuLifecycleStatus.ACTIVE
        assert sku.row_version == 3
        assert sku.last_seen_snapshot_id == ids["snapshot"]


def test_status_change_rolls_back_cas_when_audit_append_fails(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    class FailingAuditService(AuditService):
        def append(self, session: Session, draft: AuditEventDraft) -> AuditEvent:
            raise RuntimeError("audit unavailable")

    factory, ids = correction_database
    with pytest.raises(RuntimeError, match="audit unavailable"):
        CatalogCorrectionService(factory, audit_service=FailingAuditService()).append(
            account_id=ids["account"], actor_account_id=ids["account"],
            request_id="request-status-audit-failure",
            command=_command(
                ids,
                CorrectionDecisionType.SKU_STATUS_CHANGE,
                sku_id=ids["sku"],
                payload={"status": "REVIEW_REQUIRED"},
                expected_row_version=1,
            ),
        )

    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        assert sku.lifecycle_status is SkuLifecycleStatus.ACTIVE
        assert sku.row_version == 1
        assert session.scalar(select(func.count()).select_from(CatalogCorrection)) == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 0


def test_revoking_non_latest_status_change_does_not_bump_sku_version(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    service = _service(factory)
    first = service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-status-first",
        command=_command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE, sku_id=ids["sku"],
            payload={"status": "REVIEW_REQUIRED"}, expected_row_version=1,
        ),
    )
    service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-status-second",
        command=_command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE, sku_id=ids["sku"],
            payload={"status": "MISSING_LATEST"}, expected_row_version=2,
        ),
    )

    service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-revoke-non-latest-status",
        command=_command(
            ids, CorrectionDecisionType.CORRECTION_REVOKE,
            supersedes_id=first.id, reason="撤销较早状态决定",
        ),
    )

    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        assert sku.lifecycle_status is SkuLifecycleStatus.MISSING_LATEST
        assert sku.row_version == 3


def test_chained_tail_revokes_preserve_status_chain_version_ownership(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    service = _service(factory)
    first = service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-status-chain-first",
        command=_command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE, sku_id=ids["sku"],
            payload={"status": "REVIEW_REQUIRED"}, expected_row_version=1,
        ),
    )
    second = service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-status-chain-second",
        command=_command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE, sku_id=ids["sku"],
            payload={"status": "MISSING_LATEST"}, expected_row_version=2,
        ),
    )
    service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-revoke-status-chain-second",
        command=_command(
            ids, CorrectionDecisionType.CORRECTION_REVOKE,
            supersedes_id=second.id, reason="撤销链尾第二项",
        ),
    )
    service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-revoke-status-chain-first",
        command=_command(
            ids, CorrectionDecisionType.CORRECTION_REVOKE,
            supersedes_id=first.id, reason="撤销链尾第一项",
        ),
    )

    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        assert sku.lifecycle_status is SkuLifecycleStatus.ACTIVE
        assert sku.row_version == 5


def test_revoke_does_not_overwrite_later_automatic_lifecycle_update(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    service = _service(factory)
    decision = service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-status-before-automatic-update",
        command=_command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE, sku_id=ids["sku"],
            payload={"status": "REVIEW_REQUIRED"}, expected_row_version=1,
        ),
    )
    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        CatalogRepository(session).update_sku_lifecycle(
            account_id=ids["account"], source_product_id=ids["product"],
            sku_id=ids["sku"], expected_row_version=sku.row_version,
            new_status=SkuLifecycleStatus.MISSING_LATEST,
            last_seen_snapshot_id=sku.last_seen_snapshot_id,
        )

    service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-revoke-after-automatic-update",
        command=_command(
            ids, CorrectionDecisionType.CORRECTION_REVOKE,
            supersedes_id=decision.id, reason="撤销过期状态决定",
        ),
    )

    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        assert sku.lifecycle_status is SkuLifecycleStatus.MISSING_LATEST
        assert sku.row_version == 3


def test_new_status_chain_after_automatic_update_restores_its_own_baseline(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    service = _service(factory)
    first = service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-status-before-chain-boundary",
        command=_command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE, sku_id=ids["sku"],
            payload={"status": "REVIEW_REQUIRED"}, expected_row_version=1,
        ),
    )
    with factory.begin() as session:
        CatalogRepository(session).update_sku_lifecycle(
            account_id=ids["account"], source_product_id=ids["product"],
            sku_id=ids["sku"], expected_row_version=2,
            new_status=SkuLifecycleStatus.MISSING_LATEST,
            last_seen_snapshot_id=ids["snapshot"],
        )
    service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-revoke-before-chain-boundary",
        command=_command(
            ids, CorrectionDecisionType.CORRECTION_REVOKE,
            supersedes_id=first.id, reason="撤销自动更新前的旧状态决定",
        ),
    )
    second = service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-status-after-chain-boundary",
        command=_command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE, sku_id=ids["sku"],
            payload={"status": "RETIRED_CONFIRMED"}, expected_row_version=3,
        ),
    )
    service.append(
        account_id=ids["account"], actor_account_id=ids["account"],
        request_id="request-revoke-after-chain-boundary",
        command=_command(
            ids, CorrectionDecisionType.CORRECTION_REVOKE,
            supersedes_id=second.id, reason="撤销自动更新后的新状态决定",
        ),
    )

    with factory.begin() as session:
        sku = session.get(Sku, ids["sku"])
        assert sku is not None
        assert sku.lifecycle_status is SkuLifecycleStatus.MISSING_LATEST
        assert sku.row_version == 5


@pytest.mark.parametrize(
    "command_builder",
    [
        lambda ids: _command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE, sku_id=ids["sku"],
            payload={"status": "ACTIVE"}, expected_row_version=None,
        ),
        lambda ids: _command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE, sku_id=ids["sku"],
            payload={"status": "ACTIVE"}, expected_row_version=-1,
        ),
        lambda ids: _command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE, sku_id=ids["sku"],
            payload={"status": "ACTIVE"}, expected_row_version=True,
        ),
        lambda ids: _command(ids, asset_id=ids["asset"], expected_row_version=1),
    ],
)
def test_expected_row_version_contract_is_strict(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
    command_builder: object,
) -> None:
    factory, ids = correction_database
    with pytest.raises(CatalogServiceError) as raised:
        _service(factory).append(
            account_id=ids["account"], actor_account_id=ids["account"],
            request_id="request-invalid-row-version",
            command=command_builder(ids),  # type: ignore[operator]
        )
    assert raised.value.code is CatalogErrorCode.CONTRACT_INVALID


@pytest.mark.parametrize(
    "command",
    [
        lambda ids: _command(ids, asset_id=ids["asset"], payload={"extra": True}),
        lambda ids: _command(
            ids, CorrectionDecisionType.ASSET_RECLASSIFY,
            asset_id=ids["asset"], payload={"kind": "sku_image", "extra": True},
        ),
        lambda ids: _command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE,
            sku_id=ids["sku"], payload={"status": "active"},
        ),
        lambda ids: _command(
            ids, CorrectionDecisionType.SKU_MAPPING_CONFIRM, sku_id=ids["sku"]
        ),
        lambda ids: _command(ids, asset_id=ids["asset"], reason="   "),
    ],
)
def test_strict_payload_target_and_reason_are_rejected(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
    command: object,
) -> None:
    factory, ids = correction_database
    built = command(ids)  # type: ignore[operator]
    with pytest.raises(CatalogServiceError) as raised:
        _service(factory).append(
            account_id=ids["account"], actor_account_id=ids["account"],
            request_id="request-invalid", command=built,
        )
    assert raised.value.code is CatalogErrorCode.CONTRACT_INVALID
    assert "人工" not in str(raised.value)


def test_actor_draft_and_cross_scope_targets_are_rejected(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    service = _service(factory)
    with pytest.raises(CatalogServiceError) as actor_error:
        service.append(
            account_id=ids["account"], actor_account_id=uuid4(), request_id="request-actor",
            command=_command(ids, asset_id=ids["asset"]),
        )
    assert actor_error.value.code is CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH

    with pytest.raises(CatalogServiceError) as target_error:
        service.append(
            account_id=ids["account"], actor_account_id=ids["account"],
            request_id="request-target",
            command=_command(ids, asset_id=uuid4()),
        )
    assert target_error.value.code is CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH

    with factory.begin() as session:
        snapshot = session.get(CaptureSnapshot, ids["snapshot"])
        assert snapshot is not None
        snapshot.status = SnapshotStatus.DRAFT
        snapshot.confirmed_at = None
    with pytest.raises(CatalogServiceError) as draft_error:
        service.append(
            account_id=ids["account"], actor_account_id=ids["account"],
            request_id="request-draft", command=_command(ids, asset_id=ids["asset"]),
        )
    assert draft_error.value.code is CatalogErrorCode.CONTRACT_INVALID


@pytest.mark.parametrize("target", ["sku", "related", "asset", "correction"])
def test_existing_cross_product_or_snapshot_target_is_scope_mismatch(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
    target: str,
) -> None:
    factory, ids = correction_database
    if target == "sku":
        command = _command(
            ids, CorrectionDecisionType.SKU_STATUS_CHANGE,
            sku_id=ids["other_sku"], payload={"status": "ACTIVE"},
            expected_row_version=1,
        )
    elif target == "related":
        command = _command(
            ids, CorrectionDecisionType.SKU_MAPPING_CONFIRM,
            sku_id=ids["sku"], related_sku_id=ids["other_sku"],
        )
    elif target == "asset":
        command = _command(ids, asset_id=ids["other_asset"])
    else:
        command = _command(
            ids, CorrectionDecisionType.CORRECTION_REVOKE,
            supersedes_id=ids["other_correction"],
        )

    with pytest.raises(CatalogServiceError) as raised:
        _service(factory).append(
            account_id=ids["account"], actor_account_id=ids["account"],
            request_id=f"request-cross-{target}", command=command,
        )

    assert raised.value.code is CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH


def test_revoke_is_append_only_and_duplicate_or_revoke_of_revoke_is_rejected(
    correction_database: tuple[sessionmaker[Session], dict[str, UUID]],
) -> None:
    factory, ids = correction_database
    service = _service(factory)
    original = service.append(
        account_id=ids["account"], actor_account_id=ids["account"], request_id="request-one",
        command=_command(ids, asset_id=ids["asset"]),
    )
    revoke = service.append(
        account_id=ids["account"], actor_account_id=ids["account"], request_id="request-two",
        command=_command(
            ids, CorrectionDecisionType.CORRECTION_REVOKE,
            supersedes_id=original.id, reason="撤销前一决定",
        ),
    )

    with pytest.raises(CatalogServiceError) as duplicate:
        service.append(
            account_id=ids["account"], actor_account_id=ids["account"],
            request_id="request-three",
            command=_command(
                ids, CorrectionDecisionType.CORRECTION_REVOKE,
                supersedes_id=original.id, reason="再次撤销",
            ),
        )
    assert duplicate.value.code is CatalogErrorCode.VERSION_CONFLICT
    with pytest.raises(CatalogServiceError) as nested:
        service.append(
            account_id=ids["account"], actor_account_id=ids["account"],
            request_id="request-four",
            command=_command(
                ids, CorrectionDecisionType.CORRECTION_REVOKE,
                supersedes_id=revoke.id, reason="撤销撤销",
            ),
        )
    assert nested.value.code is CatalogErrorCode.CONTRACT_INVALID
    with factory() as session:
        assert session.scalar(
            select(func.count()).select_from(CatalogCorrection).where(
                CatalogCorrection.source_product_id == ids["product"]
            )
        ) == 2
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 2
