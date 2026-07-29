from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.content.generator import generate_russian_preview
from app.modules.content.models import ContentDraft, ContentPackage, ContentReview
from app.modules.content.quality import QualityFinding, evaluate_content_quality
from app.modules.evidence.models import FactPackage
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


class ContentError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class ContentDraftView:
    id: UUID
    product_id: UUID
    fact_package_id: UUID
    fact_package_version: int
    version: int
    language: str
    provider_mode: str
    prompt_version: str
    title: str
    bullets: tuple[str, ...]
    description: str
    specifications: dict[str, str]
    blockers: tuple[str, ...]
    status: str
    row_version: int


@dataclass(frozen=True, slots=True)
class QualityView:
    passed: bool
    findings: tuple[QualityFinding, ...]


@dataclass(frozen=True, slots=True)
class ContentPackageView:
    id: UUID
    product_id: UUID
    content_draft_id: UUID
    content_draft_version: int
    digest: str
    payload: dict[str, object]


class ContentService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        audit_service: AuditService | None = None,
        organization_id: UUID = INTERNAL_ORGANIZATION_ID,
    ) -> None:
        self._sessions = session_factory
        self._audit = audit_service or AuditService()
        self._organization_id = organization_id

    def generate(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        product_id: UUID,
        fact_package_id: UUID,
        idempotency_key: str,
        request_id: str,
    ) -> ContentDraftView:
        with self._sessions() as session, session.begin():
            replay = session.scalar(
                select(ContentDraft).where(
                    ContentDraft.account_id == account_id,
                    ContentDraft.idempotency_key == idempotency_key,
                )
            )
            if replay is not None:
                if replay.source_product_id != product_id or replay.fact_package_id != fact_package_id:
                    raise ContentError("CONTENT_IDEMPOTENCY_REUSED")
                return _view(replay)
            package = session.scalar(
                select(FactPackage).where(
                    FactPackage.account_id == account_id,
                    FactPackage.source_product_id == product_id,
                    FactPackage.id == fact_package_id,
                )
            )
            if package is None:
                raise ContentError("CONTENT_FACT_PACKAGE_NOT_FOUND")
            preview = generate_russian_preview(package.payload_json)
            version = (
                session.scalar(
                    select(func.max(ContentDraft.version)).where(
                        ContentDraft.account_id == account_id,
                        ContentDraft.source_product_id == product_id,
                    )
                )
                or 0
            ) + 1
            draft = ContentDraft(
                organization_id=self._organization_id,
                account_id=account_id,
                source_product_id=product_id,
                fact_package_id=package.id,
                fact_package_version=package.version,
                version=version,
                language="ru-RU",
                provider_mode=preview.provider_mode,
                prompt_version="ru-product-v1",
                title=preview.title,
                bullets_json=list(preview.bullets),
                description=preview.description,
                specifications_json=preview.specifications,
                blockers_json=list(preview.blockers),
                status="BLOCKED" if preview.blockers else "DRAFT",
                row_version=1,
                idempotency_key=idempotency_key,
                created_by_account_id=actor_id,
            )
            session.add(draft)
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="content.draft_generated",
                    entity_type="content_draft",
                    entity_id=str(draft.id),
                    request_id=request_id,
                    before=None,
                    after={"status": draft.status, "version": draft.version},
                    context={
                        "product_id": str(product_id),
                        "fact_package_id": str(package.id),
                        "provider_mode": draft.provider_mode,
                    },
                ),
            )
            return _view(draft)

    def list(self, account_id: UUID, product_id: UUID) -> tuple[ContentDraftView, ...]:
        with self._sessions() as session:
            values = session.scalars(
                select(ContentDraft)
                .where(
                    ContentDraft.account_id == account_id,
                    ContentDraft.source_product_id == product_id,
                )
                .order_by(ContentDraft.version.desc())
            ).all()
            return tuple(_view(value) for value in values)

    def quality(self, account_id: UUID, draft_id: UUID) -> QualityView:
        with self._sessions() as session:
            draft = _find_draft(session, account_id, draft_id)
            result = evaluate_content_quality(
                title=draft.title,
                bullets=draft.bullets_json,
                description=draft.description,
                blockers=draft.blockers_json,
            )
            return QualityView(result.passed, result.findings)

    def review(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        draft_id: UUID,
        decision: str,
        reason: str,
        expected_row_version: int,
        request_id: str,
    ) -> ContentDraftView:
        normalized = decision.upper()
        if normalized not in {"APPROVE", "REJECT"}:
            raise ContentError("CONTENT_REVIEW_DECISION_INVALID")
        if normalized == "REJECT" and not reason.strip():
            raise ContentError("CONTENT_REVIEW_REASON_REQUIRED")
        with self._sessions() as session, session.begin():
            draft = _find_draft(session, account_id, draft_id)
            if draft.status not in {"DRAFT", "BLOCKED"}:
                raise ContentError("CONTENT_REVIEW_STATE_INVALID")
            result = evaluate_content_quality(
                title=draft.title,
                bullets=draft.bullets_json,
                description=draft.description,
                blockers=draft.blockers_json,
            )
            if normalized == "APPROVE" and not result.passed:
                raise ContentError("CONTENT_QUALITY_GATE_FAILED")
            target = "APPROVED" if normalized == "APPROVE" else "REJECTED"
            changed = session.execute(
                update(ContentDraft)
                .where(
                    ContentDraft.account_id == account_id,
                    ContentDraft.id == draft_id,
                    ContentDraft.row_version == expected_row_version,
                )
                .values(status=target, row_version=ContentDraft.row_version + 1)
            )
            if changed.rowcount != 1:
                raise ContentError("CONTENT_VERSION_CONFLICT")
            review = ContentReview(
                organization_id=self._organization_id,
                account_id=account_id,
                content_draft_id=draft_id,
                decision=normalized,
                reason=reason.strip(),
                quality_findings_json=[
                    {"code": item.code, "field": item.field, "message": item.message}
                    for item in result.findings
                ],
                before_version=expected_row_version,
                after_version=expected_row_version + 1,
                reviewed_by_account_id=actor_id,
            )
            session.add(review)
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action=f"content.review_{normalized.lower()}",
                    entity_type="content_draft",
                    entity_id=str(draft_id),
                    request_id=request_id,
                    before={"status": draft.status, "row_version": expected_row_version},
                    after={"status": target, "row_version": expected_row_version + 1},
                    context={"reason": reason.strip()},
                ),
            )
            session.flush()
            session.refresh(draft)
            return _view(draft)

    def freeze(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        draft_id: UUID,
        idempotency_key: str,
        request_id: str,
    ) -> ContentPackageView:
        with self._sessions() as session, session.begin():
            replay = session.scalar(
                select(ContentPackage).where(
                    ContentPackage.account_id == account_id,
                    ContentPackage.idempotency_key == idempotency_key,
                )
            )
            if replay is not None:
                if replay.content_draft_id != draft_id:
                    raise ContentError("CONTENT_IDEMPOTENCY_REUSED")
                return _package_view(replay)
            existing = session.scalar(
                select(ContentPackage).where(
                    ContentPackage.account_id == account_id,
                    ContentPackage.content_draft_id == draft_id,
                )
            )
            if existing is not None:
                return _package_view(existing)
            draft = _find_draft(session, account_id, draft_id)
            if draft.status != "APPROVED":
                raise ContentError("CONTENT_FREEZE_REQUIRES_APPROVAL")
            payload: dict[str, object] = {
                "language": draft.language,
                "title": draft.title,
                "bullets": list(draft.bullets_json),
                "description": draft.description,
                "specifications": dict(draft.specifications_json),
                "fact_package_id": str(draft.fact_package_id),
                "fact_package_version": draft.fact_package_version,
                "prompt_version": draft.prompt_version,
            }
            digest = sha256(
                json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            package = ContentPackage(
                organization_id=self._organization_id,
                account_id=account_id,
                source_product_id=draft.source_product_id,
                content_draft_id=draft.id,
                content_draft_version=draft.version,
                digest=digest,
                payload_json=payload,
                idempotency_key=idempotency_key,
                frozen_by_account_id=actor_id,
            )
            session.add(package)
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="content.package_frozen",
                    entity_type="content_package",
                    entity_id=str(package.id),
                    request_id=request_id,
                    before=None,
                    after={"digest": digest, "content_draft_version": draft.version},
                    context={"product_id": str(draft.source_product_id), "external_write": False},
                ),
            )
            return _package_view(package)

    def list_packages(
        self, account_id: UUID, product_id: UUID
    ) -> tuple[ContentPackageView, ...]:
        with self._sessions() as session:
            values = session.scalars(
                select(ContentPackage)
                .where(
                    ContentPackage.account_id == account_id,
                    ContentPackage.source_product_id == product_id,
                )
                .order_by(ContentPackage.created_at.desc())
            ).all()
            return tuple(_package_view(value) for value in values)

    def export_preview(self, account_id: UUID, package_id: UUID) -> dict[str, object]:
        with self._sessions() as session:
            package = session.scalar(
                select(ContentPackage).where(
                    ContentPackage.account_id == account_id,
                    ContentPackage.id == package_id,
                )
            )
            if package is None:
                raise ContentError("CONTENT_PACKAGE_NOT_FOUND")
            return {
                "mode": "PREVIEW_ONLY",
                "external_write": False,
                "package_id": str(package.id),
                "digest": package.digest,
                "payload": dict(package.payload_json),
            }


def _view(value: ContentDraft) -> ContentDraftView:
    return ContentDraftView(
        id=value.id,
        product_id=value.source_product_id,
        fact_package_id=value.fact_package_id,
        fact_package_version=value.fact_package_version,
        version=value.version,
        language=value.language,
        provider_mode=value.provider_mode,
        prompt_version=value.prompt_version,
        title=value.title,
        bullets=tuple(value.bullets_json),
        description=value.description,
        specifications=dict(value.specifications_json),
        blockers=tuple(value.blockers_json),
        status=value.status,
        row_version=value.row_version,
    )


def _find_draft(session: Session, account_id: UUID, draft_id: UUID) -> ContentDraft:
    draft = session.scalar(
        select(ContentDraft).where(
            ContentDraft.account_id == account_id,
            ContentDraft.id == draft_id,
        )
    )
    if draft is None:
        raise ContentError("CONTENT_DRAFT_NOT_FOUND")
    return draft


def _package_view(value: ContentPackage) -> ContentPackageView:
    return ContentPackageView(
        id=value.id,
        product_id=value.source_product_id,
        content_draft_id=value.content_draft_id,
        content_draft_version=value.content_draft_version,
        digest=value.digest,
        payload=dict(value.payload_json),
    )

