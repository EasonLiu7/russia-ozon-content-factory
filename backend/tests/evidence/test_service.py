from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.modules.evidence.enums import FactDecisionAction, FactScope, FactStatus
from app.modules.evidence.service import (
    CreateFactCommand,
    EvidenceService,
    EvidenceServiceError,
)
from tests.production.fixtures import make_account, make_product, make_sku


ACCOUNT_ID = UUID(int=1)
OTHER_ACCOUNT_ID = UUID(int=2)
PRODUCT_ID = UUID(int=10)
SKU_ID = UUID(int=30)


def test_create_fact_is_idempotent_and_keeps_source_trace(session: Session) -> None:
    service = _service(session)
    command = _fact(value="不锈钢", source_ref="snapshot:20#attributes.material")

    first = service.create_fact(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        idempotency_key="fact-material",
        request_id="request-1",
        command=command,
    )
    replay = service.create_fact(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        idempotency_key="fact-material",
        request_id="request-2",
        command=command,
    )

    assert replay.id == first.id
    assert replay.source_ref == "snapshot:20#attributes.material"
    assert replay.status is FactStatus.PENDING
    assert replay.row_version == 1


def test_create_fact_rejects_reused_key_with_different_payload(session: Session) -> None:
    service = _service(session)
    service.create_fact(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        idempotency_key="same-key",
        request_id="request-1",
        command=_fact(value="不锈钢"),
    )

    with pytest.raises(EvidenceServiceError) as error:
        service.create_fact(
            account_id=ACCOUNT_ID,
            actor_id=ACCOUNT_ID,
            product_id=PRODUCT_ID,
            idempotency_key="same-key",
            request_id="request-2",
            command=_fact(value="塑料"),
        )

    assert error.value.code == "FACT_IDEMPOTENCY_KEY_REUSED"


def test_conflicting_values_block_freeze_until_one_is_selected(session: Session) -> None:
    service = _service(session)
    steel = _create(service, key="material", value="不锈钢", idempotency_key="steel")
    plastic = _create(service, key="material", value="塑料", idempotency_key="plastic")
    service.decide_fact(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        fact_id=steel.id,
        action=FactDecisionAction.CONFIRM,
        expected_version=1,
        reason="来源页面明确标注",
        request_id="confirm-steel",
    )
    service.decide_fact(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        fact_id=plastic.id,
        action=FactDecisionAction.CONFIRM,
        expected_version=1,
        reason="另一张规格图标注",
        request_id="confirm-plastic",
    )

    listed = service.list_facts(account_id=ACCOUNT_ID, product_id=PRODUCT_ID)
    assert {item.id for item in listed.conflicting_facts} == {steel.id, plastic.id}
    with pytest.raises(EvidenceServiceError) as blocked:
        service.freeze_package(
            account_id=ACCOUNT_ID,
            actor_id=ACCOUNT_ID,
            product_id=PRODUCT_ID,
            idempotency_key="package-v1",
            request_id="freeze-blocked",
        )
    assert blocked.value.code == "FACT_PACKAGE_CONFLICT_BLOCKED"

    service.resolve_conflict(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        chosen_fact_id=steel.id,
        competing_fact_ids=(plastic.id,),
        expected_versions={steel.id: 2, plastic.id: 2},
        reason="以供应商书面参数为准",
        request_id="resolve-material",
    )
    package = service.freeze_package(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        idempotency_key="package-v1",
        request_id="freeze-ok",
    )

    assert package.version == 1
    assert package.payload["facts"][0]["value"] == "不锈钢"
    assert len(package.digest) == 64


def test_high_risk_pending_fact_blocks_package(session: Session) -> None:
    service = _service(session)
    _create(
        service,
        key="certification",
        value="CE",
        idempotency_key="certification",
        high_risk=True,
    )

    with pytest.raises(EvidenceServiceError) as blocked:
        service.freeze_package(
            account_id=ACCOUNT_ID,
            actor_id=ACCOUNT_ID,
            product_id=PRODUCT_ID,
            idempotency_key="package",
            request_id="freeze",
        )

    assert blocked.value.code == "FACT_PACKAGE_UNCONFIRMED_HIGH_RISK"


def test_stale_decision_version_is_rejected(session: Session) -> None:
    service = _service(session)
    fact = _create(service, key="material", value="不锈钢", idempotency_key="material")
    service.decide_fact(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        fact_id=fact.id,
        action=FactDecisionAction.CONFIRM,
        expected_version=1,
        reason="确认",
        request_id="confirm",
    )

    with pytest.raises(EvidenceServiceError) as stale:
        service.decide_fact(
            account_id=ACCOUNT_ID,
            actor_id=ACCOUNT_ID,
            product_id=PRODUCT_ID,
            fact_id=fact.id,
            action=FactDecisionAction.REJECT,
            expected_version=1,
            reason="过期操作",
            request_id="stale",
        )

    assert stale.value.code == "FACT_VERSION_CONFLICT"
    assert stale.value.current_version == 2


def test_cross_account_product_is_hidden(session: Session) -> None:
    service = _service(session)

    with pytest.raises(EvidenceServiceError) as hidden:
        service.list_facts(account_id=OTHER_ACCOUNT_ID, product_id=PRODUCT_ID)

    assert hidden.value.code == "FACT_PRODUCT_NOT_FOUND"


def _service(session: Session) -> EvidenceService:
    session.add_all(
        [
            make_account(account_id=ACCOUNT_ID, email="owner@example.test"),
            make_account(account_id=OTHER_ACCOUNT_ID, email="other@example.test"),
            make_product(
                account_id=ACCOUNT_ID,
                product_id=PRODUCT_ID,
                supplier_product_id="product",
            ),
                make_sku(
                    account_id=ACCOUNT_ID,
                    product_id=PRODUCT_ID,
                    sku_id=SKU_ID,
                    last_seen_snapshot_id=None,
                ),
        ]
    )
    session.commit()
    return EvidenceService(
        session_factory=sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    )


def _fact(
    *,
    value: str,
    source_ref: str = "snapshot:20#attributes",
    high_risk: bool = False,
) -> CreateFactCommand:
    return CreateFactCommand(
        fact_key="material",
        value=value,
        normalized_value=value.strip().casefold(),
        unit=None,
        language="zh-CN",
        scope=FactScope.PRODUCT,
        sku_id=None,
        source_kind="SNAPSHOT_FIELD",
        source_ref=source_ref,
        confidence=0.95,
        high_risk=high_risk,
    )


def _create(
    service: EvidenceService,
    *,
    key: str,
    value: str,
    idempotency_key: str,
    high_risk: bool = False,
):
    command = _fact(value=value, high_risk=high_risk)
    command = CreateFactCommand(
        fact_key=key,
        value=command.value,
        normalized_value=command.normalized_value,
        unit=command.unit,
        language=command.language,
        scope=command.scope,
        sku_id=command.sku_id,
        source_kind=command.source_kind,
        source_ref=command.source_ref,
        confidence=command.confidence,
        high_risk=command.high_risk,
    )
    return service.create_fact(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        idempotency_key=idempotency_key,
        request_id=f"request-{idempotency_key}",
        command=command,
    )
