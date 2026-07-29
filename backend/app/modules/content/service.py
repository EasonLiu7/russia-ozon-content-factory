from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.content.generator import generate_russian_preview
from app.modules.content.models import ContentDraft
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

