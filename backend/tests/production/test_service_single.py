from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.models import AuditEvent
from app.modules.audit.service import AuditService
from app.modules.catalog.types import SnapshotStatus
from app.modules.production.enums import ProductionSelectionStatus
from app.modules.production.models import ProductionConfigCommand, SkuProductionConfig
from app.modules.production.rules import ImageQuantities, ProductionTarget
from app.modules.production.service import (
    ConfigureCommand,
    ProductionConfigService,
    ProductionServiceError,
)
from tests.production.fixtures import (
    make_account,
    make_product,
    make_sku,
    make_snapshot,
    make_snapshot_sku,
)


ACCOUNT_ID = UUID(int=1)
PRODUCT_ID = UUID(int=10)
SNAPSHOT_ID = UUID(int=20)
SKU_ID = UUID(int=30)


def test_configure_one_creates_then_requires_the_current_version(session: Session) -> None:
    service = _service(session)

    created = service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_ID,
        idempotency_key="create-v1",
        request_id="request-create-v1",
        command=_command(expected_version=0),
    )

    assert created.config.version == 1
    with pytest.raises(ProductionServiceError) as conflict:
        service.configure_one(
            account_id=ACCOUNT_ID,
            actor_id=ACCOUNT_ID,
            sku_id=SKU_ID,
            idempotency_key="stale-create",
            request_id="request-stale-create",
            command=_command(expected_version=0),
        )
    assert conflict.value.code == "SKU_CONFIG_VERSION_CONFLICT"
    assert conflict.value.current_version == 1

    updated = service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_ID,
        idempotency_key="update-v2",
        request_id="request-update-v2",
        command=_command(expected_version=1, main=2),
    )

    assert updated.config.version == 2


def test_configure_one_replays_identical_key_without_extra_version_or_audit(session: Session) -> None:
    service = _service(session)
    command = _command(expected_version=0)

    first = service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_ID,
        idempotency_key="same-key",
        request_id="request-first",
        command=command,
    )
    replay = service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_ID,
        idempotency_key="same-key",
        request_id="request-retry",
        command=command,
    )

    assert replay == first
    with sessionmaker(bind=session.get_bind(), expire_on_commit=False)() as inspect:
        assert inspect.scalar(select(SkuProductionConfig.row_version).where(SkuProductionConfig.sku_id == SKU_ID)) == 1
        assert len(inspect.scalars(select(AuditEvent)).all()) == 1


def test_configure_one_rejects_reused_key_with_different_request(session: Session) -> None:
    service = _service(session)
    service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_ID,
        idempotency_key="reused-key",
        request_id="request-first",
        command=_command(expected_version=0),
    )

    with pytest.raises(ProductionServiceError) as reused:
        service.configure_one(
            account_id=ACCOUNT_ID,
            actor_id=ACCOUNT_ID,
            sku_id=SKU_ID,
            idempotency_key="reused-key",
            request_id="request-different",
            command=_command(expected_version=0, main=2),
        )

    assert reused.value.code == "SKU_CONFIG_IDEMPOTENCY_KEY_REUSED"


def test_configure_one_clears_quantities_atomically_when_leaving_selected(session: Session) -> None:
    service = _service(session)
    service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_ID,
        idempotency_key="select",
        request_id="request-select",
        command=_command(expected_version=0, main=2),
    )

    changed = service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_ID,
        idempotency_key="not-selected",
        request_id="request-not-selected",
        command=ConfigureCommand(
            expected_version=1,
            target=ProductionTarget(
                status=ProductionSelectionStatus.NOT_SELECTED,
                quantities=ImageQuantities(main=2),
            ),
        ),
    )

    assert changed.config.quantities == ImageQuantities()
    assert changed.quantities_cleared is True


def test_configure_one_binds_current_dimension_evidence(session: Session) -> None:
    service = _service(session, dimension_attributes=[{"name_zh": "尺寸", "value_zh": "10×20 cm"}])

    result = service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_ID,
        idempotency_key="dimension-evidence",
        request_id="request-dimension-evidence",
        command=_command(expected_version=0, dimension=1),
    )

    assert result.config.dimension_evidence_snapshot_id == SNAPSHOT_ID
    assert result.config.dimension_evidence_digest is not None
    assert len(result.config.dimension_evidence_digest) == 64


def test_configure_one_rolls_back_config_and_command_when_audit_append_fails(session: Session) -> None:
    service = _service(session, audit_service=_FailingAuditService())

    with pytest.raises(RuntimeError, match="audit failed"):
        service.configure_one(
            account_id=ACCOUNT_ID,
            actor_id=ACCOUNT_ID,
            sku_id=SKU_ID,
            idempotency_key="audit-failure",
            request_id="request-audit-failure",
            command=_command(expected_version=0),
        )

    with sessionmaker(bind=session.get_bind(), expire_on_commit=False)() as inspect:
        assert inspect.scalars(select(SkuProductionConfig)).all() == []
        assert inspect.scalars(select(ProductionConfigCommand)).all() == []


def test_configure_one_audit_context_excludes_reason_and_raw_attributes(session: Session) -> None:
    service = _service(session, dimension_attributes=[{"name_zh": "尺寸", "value_zh": "10×20 cm"}])

    service.configure_one(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        sku_id=SKU_ID,
        idempotency_key="safe-audit",
        request_id="request-safe-audit",
        command=ConfigureCommand(
            expected_version=0,
            target=ProductionTarget(
                status=ProductionSelectionStatus.INSUFFICIENT_DATA,
                quantities=ImageQuantities(),
                insufficient_reason="customer-secret-reason",
            ),
        ),
    )

    with sessionmaker(bind=session.get_bind(), expire_on_commit=False)() as inspect:
        event = inspect.scalar(select(AuditEvent))
    assert event is not None
    assert "customer-secret-reason" not in str(event.context)
    assert "10×20 cm" not in str(event.context)
    assert "attributes" not in event.context


def _service(
    session: Session,
    *,
    audit_service: AuditService | None = None,
    dimension_attributes: list[dict[str, object]] | None = None,
) -> ProductionConfigService:
    session.add_all(
        [
            make_account(account_id=ACCOUNT_ID, email="owner@example.test"),
            make_product(account_id=ACCOUNT_ID, product_id=PRODUCT_ID, supplier_product_id="product"),
            make_snapshot(
                account_id=ACCOUNT_ID,
                product_id=PRODUCT_ID,
                snapshot_id=SNAPSHOT_ID,
                digest="a" * 64,
                status=SnapshotStatus.CONFIRMED,
            ),
            make_sku(
                account_id=ACCOUNT_ID,
                product_id=PRODUCT_ID,
                sku_id=SKU_ID,
                last_seen_snapshot_id=SNAPSHOT_ID,
            ),
            make_snapshot_sku(
                account_id=ACCOUNT_ID,
                product_id=PRODUCT_ID,
                snapshot_id=SNAPSHOT_ID,
                snapshot_sku_id=UUID(int=40),
                sku_id=SKU_ID,
                attributes_json=dimension_attributes or [],
            ),
        ]
    )
    session.commit()
    return ProductionConfigService(
        session_factory=sessionmaker(bind=session.get_bind(), expire_on_commit=False),
        audit_service=audit_service or AuditService(),
    )


def _command(*, expected_version: int, main: int = 1, dimension: int = 0) -> ConfigureCommand:
    return ConfigureCommand(
        expected_version=expected_version,
        target=ProductionTarget(
            status=ProductionSelectionStatus.SELECTED,
            quantities=ImageQuantities(main=main, dimension=dimension),
        ),
    )


class _FailingAuditService(AuditService):
    def append(self, session: Session, draft: object) -> AuditEvent:
        raise RuntimeError("audit failed")
