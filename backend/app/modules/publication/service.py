from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import json
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.content.models import ContentPackage
from app.modules.image_generation.models import ImageAssetPackage
from app.modules.publication.models import PublicationDryRun
from app.modules.publication.ozon_provider import OzonTargetSnapshot


class PublicationError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class CreateDryRun:
    content_package_id: UUID
    image_package_ids: tuple[UUID, ...]
    platform: str
    store_reference: str
    category_id: str
    type_id: str
    offer_id: str
    price: Decimal
    currency: str
    ozon_target: OzonTargetSnapshot | None = None


@dataclass(frozen=True, slots=True)
class DryRunView:
    id: UUID
    product_id: UUID
    platform: str
    store_reference: str
    payload: dict[str, object]
    validations: list[dict[str, str]]
    digest: str
    status: str


class PublicationService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        organization_id: UUID,
        audit_service: AuditService | None = None,
    ) -> None:
        self._sessions = session_factory
        self._organization_id = organization_id
        self._audit = audit_service or AuditService()

    def create_dry_run(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        product_id: UUID,
        command: CreateDryRun,
        idempotency_key: str,
        request_id: str,
    ) -> DryRunView:
        if command.platform != "OZON":
            raise PublicationError("PUBLICATION_PLATFORM_UNSUPPORTED")
        if command.price <= 0 or command.currency != "RUB":
            raise PublicationError("PUBLICATION_PRICE_INVALID")
        if (
            not command.store_reference.strip()
            or not command.category_id.strip()
            or not command.type_id.strip()
        ):
            raise PublicationError("PUBLICATION_TARGET_INVALID")
        with self._sessions() as session, session.begin():
            replay = session.scalar(
                select(PublicationDryRun).where(
                    PublicationDryRun.account_id == account_id,
                    PublicationDryRun.idempotency_key == idempotency_key,
                )
            )
            if replay is not None:
                return _view(replay)
            content = session.scalar(
                select(ContentPackage).where(
                    ContentPackage.account_id == account_id,
                    ContentPackage.id == command.content_package_id,
                    ContentPackage.source_product_id == product_id,
                )
            )
            if content is None:
                raise PublicationError("PUBLICATION_CONTENT_PACKAGE_NOT_FOUND")
            image_packages: list[ImageAssetPackage] = []
            if command.image_package_ids:
                image_packages = list(
                    session.scalars(
                        select(ImageAssetPackage).where(
                            ImageAssetPackage.account_id == account_id,
                            ImageAssetPackage.source_product_id == product_id,
                            ImageAssetPackage.id.in_(command.image_package_ids),
                        )
                    ).all()
                )
                if len(image_packages) != len(set(command.image_package_ids)):
                    raise PublicationError("PUBLICATION_IMAGE_PACKAGE_NOT_FOUND")
            validations: list[dict[str, str]] = []
            title = str(content.payload_json.get("title", "")).strip()
            if not title:
                validations.append({"code": "OZON_TITLE_REQUIRED", "severity": "BLOCKING"})
            if not image_packages:
                validations.append({"code": "OZON_IMAGE_REQUIRED", "severity": "BLOCKING"})
            payload: dict[str, object] = {
                "offer_id": command.offer_id.strip(),
                "name": title,
                "description": content.payload_json.get("description", ""),
                "category_id": command.category_id.strip(),
                "type_id": command.type_id.strip(),
                "price": str(command.price),
                "currency": command.currency,
                "image_package_digests": [item.digest for item in image_packages],
                "source_content_digest": content.digest,
            }
            if command.ozon_target is not None:
                payload["ozon_read_validation"] = {
                    "seller_id": command.ozon_target.seller_id,
                    "warehouse_count": command.ozon_target.warehouse_count,
                    "description_category_id": command.ozon_target.description_category_id,
                    "type_id": command.ozon_target.type_id,
                    "category_name": command.ozon_target.category_name,
                }
                validations.append(
                    {"code": "OZON_TARGET_READ_VERIFIED", "severity": "INFO"}
                )
            digest = sha256(
                json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            status = (
                "BLOCKED"
                if any(item["severity"] == "BLOCKING" for item in validations)
                else "READY"
            )
            dry_run = PublicationDryRun(
                organization_id=self._organization_id,
                account_id=account_id,
                source_product_id=product_id,
                content_package_id=content.id,
                platform=command.platform,
                store_reference=command.store_reference.strip(),
                category_id=command.category_id.strip(),
                payload_json=payload,
                validation_json=validations,
                digest=digest,
                status=status,
                idempotency_key=idempotency_key,
                created_by_account_id=actor_id,
            )
            session.add(dry_run)
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="publication.dry_run_created",
                    entity_type="publication_dry_run",
                    entity_id=str(dry_run.id),
                    request_id=request_id,
                    before=None,
                    after={"status": status, "digest": digest},
                    context={"platform": "OZON", "external_write": False},
                ),
            )
            return _view(dry_run)

    def list_dry_runs(self, *, account_id: UUID, product_id: UUID) -> tuple[DryRunView, ...]:
        with self._sessions() as session:
            rows = session.scalars(
                select(PublicationDryRun)
                .where(
                    PublicationDryRun.account_id == account_id,
                    PublicationDryRun.source_product_id == product_id,
                )
                .order_by(PublicationDryRun.created_at.desc())
            ).all()
            return tuple(_view(row) for row in rows)


def _view(row: PublicationDryRun) -> DryRunView:
    return DryRunView(
        id=row.id,
        product_id=row.source_product_id,
        platform=row.platform,
        store_reference=row.store_reference,
        payload=row.payload_json,
        validations=row.validation_json,
        digest=row.digest,
        status=row.status,
    )
