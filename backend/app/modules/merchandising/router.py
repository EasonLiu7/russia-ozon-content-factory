from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal, ROUND_UP
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.accounts.router import ApiError, get_database_session
from app.modules.catalog.models import Asset, CaptureSnapshot, SnapshotSku, SourceProduct
from app.modules.catalog.types import SnapshotStatus
from app.modules.content.models import ContentPackage
from app.modules.image_generation.models import ImageAssetPackage, ImageGenerationJob
from app.modules.image_generation.pricing import quote_image_request
from app.modules.merchandising.models import (
    ListingReadyPackage, MasterProduct, MasterVariant, PlatformMapping,
    PricingOverride, PricingPolicy, PricingQuote, ProductProductionJob, ProductProductionJobItem,
    ProductRevision, ProductSource, ProductSourceRevision, ShippingRate,
)
from app.modules.merchandising.content_provider import (
    LocalizedContentError,
    OpenAICompatibleContentProvider,
)
from app.modules.merchandising.schemas import (
    Claim1688Snapshot, ListingPackageCreate, ListingPackageReview,
    MerchandisingDryRunCreate, PlatformMappingUpsert, PricingOverrideUpsert,
    PricingPolicyUpsert, PricingQuoteCreate, ShippingRateUpsert,
    ProductCreate, ProductProductionJobCreate, ProductUpdate, Refresh1688Source, SelfOwnedBatchCreate,
    ProductAutomationGenerate, ProductAutomationUpdate, SourceCreate, SourceUpdate, VariantInput,
)
from app.modules.publication.ozon_provider import OzonReadError, OzonReadOnlyClient
from app.modules.tenancy.dependencies import require_tenant_capability
from app.modules.tenancy.service import TenantContext

merchandising_router = APIRouter()
ReadContext = Annotated[TenantContext, Depends(require_tenant_capability("product:read"))]
WriteContext = Annotated[TenantContext, Depends(require_tenant_capability("sku:configure"))]
Db = Annotated[Session, Depends(get_database_session)]


def _product(session: Session, context: TenantContext, product_id: UUID) -> MasterProduct:
    item = session.scalar(select(MasterProduct).where(
        MasterProduct.id == product_id,
        MasterProduct.organization_id == context.organization_id,
        MasterProduct.business_space_id == context.business_space_id,
    ))
    if item is None:
        raise ApiError(status_code=404, code="RESOURCE_NOT_FOUND", message="商品不存在")
    return item


def _revision(session: Session, context: TenantContext, product: MasterProduct, kind: str, snapshot: dict[str, object]) -> None:
    session.add(ProductRevision(
        organization_id=context.organization_id,
        business_space_id=context.business_space_id,
        product_id=product.id,
        revision_type=kind,
        snapshot_json=snapshot,
        actor_account_id=context.account_id,
    ))


def _variants(session: Session, product_id: UUID) -> list[MasterVariant]:
    return list(session.scalars(select(MasterVariant).where(MasterVariant.product_id == product_id).order_by(MasterVariant.sku_code)))


def _source_view(item: ProductSource) -> dict[str, object]:
    priority_value = item.business_data_json.get(
        "priority", item.source_snapshot_json.get("priority", 100)
    )
    priority = int(priority_value) if isinstance(priority_value, (str, int)) else 100
    return {
        "id": str(item.id), "source_type": item.source_type, "external_id": item.external_id,
        "url": item.url, "supplier_name": item.supplier_name, "is_primary": item.is_primary,
        "purchase_price": format(item.purchase_price, ".4f") if item.purchase_price is not None else None,
        "currency": item.currency, "source_snapshot": item.source_snapshot_json,
        "business_data": item.business_data_json, "priority": priority,
        "row_version": item.row_version,
        "updated_at": item.updated_at.isoformat(),
    }


def _snapshot_skus(session: Session, snapshot_id: UUID) -> list[SnapshotSku]:
    return list(
        session.scalars(
            select(SnapshotSku)
            .where(SnapshotSku.snapshot_id == snapshot_id)
            .order_by(SnapshotSku.supplier_sku_id_observed, SnapshotSku.id)
        )
    )


def _sku_snapshot(values: list[SnapshotSku]) -> list[dict[str, object]]:
    return [
        {
            "sku_id": str(value.sku_id),
            "supplier_sku_id": value.supplier_sku_id_observed,
            "name": value.supplier_sku_name_zh,
            "attributes": value.attributes_json,
            "attributes_digest": value.attributes_digest,
            "price_cny": str(value.price_cny) if value.price_cny is not None else None,
            "minimum_order_quantity": (
                str(value.minimum_order_quantity)
                if value.minimum_order_quantity is not None
                else None
            ),
        }
        for value in values
    ]


def _mark_packages_stale(
    session: Session, product_id: UUID, reason: str
) -> None:
    for item in session.scalars(
        select(ListingReadyPackage).where(
            ListingReadyPackage.product_id == product_id,
            ListingReadyPackage.status.in_(("READY", "APPROVED", "FROZEN")),
        )
    ):
        item.status = "STALE"
        validation = dict(item.validation_json)
        validation["stale_reason"] = reason
        item.validation_json = validation


def _pricing_gate_passed(quote: PricingQuote) -> bool:
    gate = quote.calculation_json.get("gate")
    return isinstance(gate, dict) and bool(gate.get("passed"))


def _json_safe(value: object) -> object:
    return json.loads(json.dumps(value, default=str, ensure_ascii=False))


def _pricing_policy_view(value: PricingPolicy) -> dict[str, object]:
    return {
        "id": str(value.id), "platform": value.platform, "name": value.name,
        "settings": value.settings_json, "row_version": value.row_version,
        "updated_at": value.updated_at.isoformat(),
    }


def _shipping_rate_view(value: ShippingRate) -> dict[str, object]:
    return {
        "id": str(value.id), "platform": value.platform, "route_code": value.route_code,
        "name": value.name, "settings": value.settings_json, "enabled": value.enabled,
        "row_version": value.row_version, "updated_at": value.updated_at.isoformat(),
    }


def _pricing_override_view(value: PricingOverride) -> dict[str, object]:
    return {
        "id": str(value.id), "variant_id": str(value.variant_id),
        "platform": value.platform, "settings": value.settings_json,
        "row_version": value.row_version, "updated_at": value.updated_at.isoformat(),
    }


def _variant_summary(variants: list[MasterVariant]) -> str:
    values: list[str] = []
    for variant in variants:
        for key, value in variant.option_values_json.items():
            if key == "source_sku_id":
                continue
            if key == "source_attributes" and isinstance(value, list):
                for attribute in value:
                    if isinstance(attribute, dict) and attribute.get("value") is not None:
                        values.append(str(attribute["value"]))
                continue
            if isinstance(value, (str, int, float)):
                values.append(str(value))
    unique = list(dict.fromkeys(value for value in values if value.strip()))
    return " / ".join(unique[:3]) or f"{len(variants)} 个 SKU"


def _source_thumbnail(session: Session, sources: list[ProductSource]) -> str | None:
    primary = next((item for item in sources if item.is_primary), None)
    if primary is None:
        return None
    images = primary.business_data_json.get("images")
    if isinstance(images, list):
        first = next((str(value) for value in images if str(value).strip()), None)
        if first:
            return first
    snapshot_id = primary.source_snapshot_json.get("accepted_snapshot_id")
    if not snapshot_id:
        return None
    try:
        parsed_snapshot_id = UUID(str(snapshot_id))
    except ValueError:
        return None
    asset = session.scalar(
        select(Asset)
        .where(
            Asset.snapshot_id == parsed_snapshot_id,
            Asset.kind.in_(("product_image", "sku_image")),
            Asset.source_url_canonical.is_not(None),
        )
        .order_by(Asset.kind, Asset.created_at, Asset.id)
    )
    return asset.source_url_canonical if asset is not None else None


def _snapshot_thumbnail(session: Session, snapshot: CaptureSnapshot) -> str | None:
    manifest_images = snapshot.manifest_json.get("images") or snapshot.manifest_json.get(
        "image_urls"
    )
    if isinstance(manifest_images, list):
        for value in manifest_images:
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, dict):
                for key in ("url", "source_url", "source_url_canonical"):
                    candidate = value.get(key)
                    if isinstance(candidate, str) and candidate.strip():
                        return candidate.strip()
    asset = session.scalar(
        select(Asset)
        .where(
            Asset.snapshot_id == snapshot.id,
            Asset.kind.in_(("product_image", "sku_image")),
            Asset.source_url_canonical.is_not(None),
        )
        .order_by(Asset.kind, Asset.created_at, Asset.id)
    )
    return asset.source_url_canonical if asset is not None else None


def _production_summary(
    session: Session,
    product: MasterProduct,
    variants: list[MasterVariant],
    sources: list[ProductSource],
    mappings: list[PlatformMapping],
    packages: list[ListingReadyPackage],
    quotes: list[PricingQuote],
) -> dict[str, object]:
    primary = next((item for item in sources if item.is_primary), None)
    mapping = next((item for item in mappings if item.platform == "OZON"), None)
    required_value = mapping.attributes_json.get("required_attribute_ids", []) if mapping is not None else []
    required = list(required_value) if isinstance(required_value, list) else []
    attribute_values = (
        mapping.attributes_json.get("values", {}) if mapping is not None else {}
    )
    if not isinstance(attribute_values, dict):
        attribute_values = {}
    missing_attributes = [
        str(attribute_id)
        for attribute_id in required
        if str(attribute_id) not in attribute_values
    ]
    attribute_completion = 0
    if mapping is not None:
        attribute_completion = (
            100
            if not required
            else round(((len(required) - len(missing_attributes)) / len(required)) * 100)
        )

    latest_quote = quotes[0] if quotes else None
    latest_package = max(packages, key=lambda item: item.created_at) if packages else None
    blockers: list[str] = []
    if primary is None:
        blockers.append("PRIMARY_SOURCE_REQUIRED")
    elif mapping is None:
        blockers.append("PLATFORM_MAPPING_REQUIRED")
    elif missing_attributes:
        blockers.append("REQUIRED_ATTRIBUTES_MISSING")
    elif latest_quote is None:
        blockers.append("PRICING_QUOTE_REQUIRED")
    elif not _pricing_gate_passed(latest_quote):
        blockers.append("LOW_MARGIN_BLOCKED")
    elif latest_package is not None and latest_package.status == "STALE":
        blockers.append("LISTING_PACKAGE_STALE")

    if primary is None:
        stage, stage_label, action_code, action_label = (
            "SOURCE", "货源确认", "BIND_PRIMARY_SOURCE", "绑定主货源"
        )
    elif mapping is None or missing_attributes:
        stage, stage_label, action_code, action_label = (
            "MAPPING", "类目与属性", "EDIT_PLATFORM_MAPPING", "完善类目与属性"
        )
    elif latest_quote is None or not _pricing_gate_passed(latest_quote):
        stage, stage_label, action_code, action_label = (
            "PRICING", "定价与利润", "RUN_PRICING", "完成利润试算"
        )
    elif latest_package is None or latest_package.status in {"BLOCKED", "STALE"}:
        stage, stage_label, action_code, action_label = (
            "CONTENT", "内容与图片", "PREPARE_LISTING_PACKAGE", "完善内容与图片"
        )
    elif latest_package.status in {"PENDING_REVIEW", "APPROVED"}:
        stage, stage_label, action_code, action_label = (
            "REVIEW", "审核与冻结", "REVIEW_LISTING_PACKAGE", "审核并冻结商品包"
        )
    else:
        stage, stage_label, action_code, action_label = (
            "DRY_RUN", "刊登预检", "RUN_DRY_RUN", "运行 Ozon Dry-run"
        )

    thumbnail_url = _source_thumbnail(session, sources)
    latest_margin_rate = None
    if latest_quote is not None:
        margin = latest_quote.calculation_json.get("margin_rate")
        if margin is not None:
            latest_margin_rate = str(margin)
    return {
        "identity": {
            "thumbnail_url": thumbnail_url,
            "image_state": "AVAILABLE" if thumbnail_url else "MISSING",
            "source_title": (
                str(primary.business_data_json.get("title"))
                if primary is not None and primary.business_data_json.get("title")
                else str(primary.source_snapshot_json.get("source_title"))
                if primary is not None and primary.source_snapshot_json.get("source_title")
                else product.name
            ),
            "source_platform": primary.source_type if primary is not None else None,
            "supplier_name": primary.supplier_name if primary is not None else None,
            "variant_summary": _variant_summary(variants),
        },
        "stage": stage,
        "stage_label": stage_label,
        "blockers": blockers,
        "next_action": {"code": action_code, "label": action_label},
        "metrics": {
            "sku_count": len(variants),
            "source_count": len(sources),
            "backup_source_count": len([item for item in sources if not item.is_primary]),
            "attribute_completion": attribute_completion,
            "latest_margin_rate": latest_margin_rate,
        },
        "assignee": str(product.assignee_account_id) if product.assignee_account_id else None,
    }


def _ozon_client(request: Request) -> OzonReadOnlyClient:
    settings = request.app.state.settings
    return OzonReadOnlyClient(
        base_url=settings.ozon_api_base_url,
        client_id=settings.ozon_client_id.get_secret_value(),
        api_key=settings.ozon_api_key.get_secret_value(),
        store_reference=settings.ozon_store_reference,
        timeout_seconds=settings.ozon_timeout_seconds,
    )


def _product_view(session: Session, product: MasterProduct) -> dict[str, object]:
    variants = _variants(session, product.id)
    revisions = list(session.scalars(select(ProductRevision).where(ProductRevision.product_id == product.id).order_by(ProductRevision.created_at)))
    sources = list(session.scalars(select(ProductSource).where(ProductSource.product_id == product.id)))
    mappings = list(session.scalars(select(PlatformMapping).where(PlatformMapping.product_id == product.id)))
    packages = list(session.scalars(select(ListingReadyPackage).where(ListingReadyPackage.product_id == product.id)))
    quotes = (
        list(
            session.scalars(
                select(PricingQuote)
                .where(PricingQuote.variant_id.in_([variant.id for variant in variants]))
                .order_by(PricingQuote.created_at.desc(), PricingQuote.id.desc())
            )
        )
        if variants
        else []
    )
    primary_catalog_product_id = next(
        (
            str(source.source_snapshot_json.get("source_product_id"))
            for source in sources
            if source.is_primary and source.source_snapshot_json.get("source_product_id")
        ),
        None,
    )
    return {
        "id": str(product.id), "product_code": product.product_code, "name": product.name,
        "brand": product.brand, "default_language": product.default_language,
        "status": product.status, "row_version": product.row_version,
        "automation": product.automation_json,
        "catalog_product_id": primary_catalog_product_id,
        "variants": [{"id": str(v.id), "sku_code": v.sku_code, "option_values": v.option_values_json, "barcode": v.barcode, "status": v.status} for v in variants],
        "sources": [_source_view(s) for s in sources],
        "platform_mappings": [
            {
                "platform": m.platform,
                "category_id": m.category_id,
                "type_id": m.type_id,
                "attributes": m.attributes_json,
                "packaging": m.packaging_json,
                "compliance": m.compliance_json,
                "rule_version": m.rule_version,
                "updated_at": m.updated_at.isoformat(),
            }
            for m in mappings
        ],
        "pricing_quotes": [
            {
                "id": str(quote.id),
                "variant_id": str(quote.variant_id),
                "platform": quote.platform,
                "currency": quote.currency,
                "recommended_price": str(quote.recommended_price),
                "calculation": quote.calculation_json,
                "gate": quote.calculation_json.get("gate", {}),
                "created_at": quote.created_at.isoformat(),
            }
            for quote in quotes
        ],
        "revisions": [{"id": str(r.id), "revision_type": r.revision_type, "snapshot": r.snapshot_json} for r in revisions],
        "readiness": {
            "has_primary_source": any(s.is_primary for s in sources),
            "mapped_platforms": [m.platform for m in mappings],
            "listing_ready": any(p.status in {"READY", "FROZEN"} for p in packages),
        },
        "production_summary": _production_summary(
            session, product, variants, sources, mappings, packages, quotes
        ),
    }


def _production_job_view(session: Session, job: ProductProductionJob) -> dict[str, object]:
    def iso_utc(value: datetime | None) -> str | None:
        if value is None:
            return None
        normalized = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return normalized.isoformat().replace("+00:00", "Z")

    items = list(
        session.scalars(
            select(ProductProductionJobItem)
            .where(ProductProductionJobItem.job_id == job.id)
            .order_by(ProductProductionJobItem.sequence)
        )
    )
    return {
        "id": str(job.id),
        "action": job.action,
        "status": job.status,
        "summary": {
            "total": job.requested_count,
            "succeeded": job.succeeded_count,
            "failed": job.failed_count,
        },
        "items": [
            {
                "product_id": str(item.requested_product_id),
                "status": item.status,
                "code": item.code,
                "message": item.message,
                "output": item.output_json,
            }
            for item in items
        ],
        "created_at": iso_utc(job.created_at),
        "completed_at": iso_utc(job.completed_at),
    }


@merchandising_router.post("/production/jobs", status_code=status.HTTP_201_CREATED)
def create_production_job(
    payload: ProductProductionJobCreate,
    context: WriteContext,
    session: Db,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ],
) -> dict[str, object]:
    request_document = payload.model_dump(mode="json")
    request_digest = hashlib.sha256(
        json.dumps(request_document, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    existing = session.scalar(
        select(ProductProductionJob).where(
            ProductProductionJob.organization_id == context.organization_id,
            ProductProductionJob.business_space_id == context.business_space_id,
            ProductProductionJob.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_digest != request_digest:
            raise ApiError(
                status_code=409,
                code="IDEMPOTENCY_KEY_REUSED",
                message="幂等键已用于不同的批量任务请求",
            )
        return _production_job_view(session, existing)

    job = ProductProductionJob(
        organization_id=context.organization_id,
        business_space_id=context.business_space_id,
        action=payload.action,
        status="RUNNING",
        idempotency_key=idempotency_key,
        request_digest=request_digest,
        parameters_json=payload.parameters,
        requested_count=len(payload.product_ids),
        actor_account_id=context.account_id,
    )
    session.add(job)
    session.flush()

    succeeded = 0
    failed = 0
    for sequence, product_id in enumerate(payload.product_ids, start=1):
        product = session.scalar(
            select(MasterProduct).where(
                MasterProduct.id == product_id,
                MasterProduct.organization_id == context.organization_id,
                MasterProduct.business_space_id == context.business_space_id,
            )
        )
        item_status = "FAILED"
        code = "PRODUCT_NOT_FOUND"
        message = "商品不存在或不属于当前业务空间"
        output: dict[str, object] = {}
        if product is not None and payload.action == "ASSIGN_OWNER":
            raw_assignee = payload.parameters.get("assignee_account_id")
            if raw_assignee == "CURRENT":
                assignee_id = context.account_id
            else:
                try:
                    assignee_id = UUID(str(raw_assignee))
                except (TypeError, ValueError):
                    assignee_id = None
            if assignee_id is None:
                item_status = "NOT_EXECUTABLE"
                code = "ASSIGNEE_REQUIRED"
                message = "必须提供有效的负责人账号 ID"
            else:
                if assignee_id != context.account_id:
                    item_status = "NOT_EXECUTABLE"
                    code = "ASSIGNEE_NOT_IN_SCOPE"
                    message = "负责人不属于当前已验证的组织成员范围"
                else:
                    product.assignee_account_id = assignee_id
                    product.row_version += 1
                    _revision(
                        session,
                        context,
                        product,
                        "PRODUCTION_OWNER_ASSIGNED",
                        {"assignee_account_id": str(assignee_id), "job_id": str(job.id)},
                    )
                    item_status = "SUCCEEDED"
                    code = "OWNER_ASSIGNED"
                    message = "负责人已分配"
                    output = {"assignee_account_id": str(assignee_id), "row_version": product.row_version}
        elif product is not None:
            item_status = "NOT_EXECUTABLE"
            code = "EXECUTOR_NOT_AVAILABLE"
            message = "该批量动作的真实执行器尚未接入，任务未执行"

        if item_status == "SUCCEEDED":
            succeeded += 1
        else:
            failed += 1
        session.add(
            ProductProductionJobItem(
                job_id=job.id,
                sequence=sequence,
                requested_product_id=product_id,
                status=item_status,
                code=code,
                message=message,
                output_json=output,
            )
        )

    job.succeeded_count = succeeded
    job.failed_count = failed
    job.status = "COMPLETED" if failed == 0 else "COMPLETED_WITH_ERRORS"
    job.completed_at = datetime.now(UTC)
    session.flush()
    return _production_job_view(session, job)


@merchandising_router.post("/products", status_code=status.HTTP_201_CREATED)
def create_product(payload: ProductCreate, context: WriteContext, session: Db) -> dict[str, object]:
    product = MasterProduct(
        organization_id=context.organization_id, business_space_id=context.business_space_id,
        product_code=payload.product_code, name=payload.name, brand=payload.brand,
        default_language=payload.default_language, created_by_account_id=context.account_id,
    )
    session.add(product)
    session.flush()
    for value in payload.variants:
        session.add(MasterVariant(
            organization_id=context.organization_id, business_space_id=context.business_space_id,
            product_id=product.id, sku_code=value.sku_code,
            option_values_json=value.option_values, barcode=value.barcode,
        ))
    _revision(session, context, product, "PRODUCT_CREATED", {"product_code": product.product_code, "name": product.name})
    session.flush()
    return _product_view(session, product)


@merchandising_router.post("/products/claim-1688", status_code=status.HTTP_201_CREATED)
def claim_1688_snapshot(
    payload: Claim1688Snapshot, context: WriteContext, session: Db
) -> dict[str, object]:
    source_product = session.scalar(
        select(SourceProduct).where(
            SourceProduct.id == payload.source_product_id,
            SourceProduct.account_id == context.account_id,
            SourceProduct.organization_id == context.organization_id,
        )
    )
    snapshot = session.scalar(
        select(CaptureSnapshot).where(
            CaptureSnapshot.id == payload.snapshot_id,
            CaptureSnapshot.source_product_id == payload.source_product_id,
            CaptureSnapshot.account_id == context.account_id,
            CaptureSnapshot.status == SnapshotStatus.CONFIRMED,
        )
    )
    if source_product is None or snapshot is None:
        raise ApiError(
            status_code=404,
            code="CONFIRMED_1688_SNAPSHOT_NOT_FOUND",
            message="未找到当前组织可认领的已确认 1688 商品快照",
        )
    existing_source = session.scalar(
        select(ProductSource).where(
            ProductSource.organization_id == context.organization_id,
            ProductSource.business_space_id == context.business_space_id,
            ProductSource.source_type == "1688",
            ProductSource.external_id == source_product.supplier_product_id,
        )
    )
    if existing_source is not None:
        raise ApiError(
            status_code=409,
            code="SOURCE_ALREADY_CLAIMED",
            message="该 1688 货源已被认领为标准商品",
        )
    observed = _snapshot_skus(session, snapshot.id)
    if not observed:
        raise ApiError(
            status_code=409,
            code="CONFIRMED_1688_SNAPSHOT_HAS_NO_SKUS",
            message="1688 快照没有可用 SKU",
        )
    product = MasterProduct(
        organization_id=context.organization_id,
        business_space_id=context.business_space_id,
        product_code=payload.product_code,
        name=payload.name,
        brand=payload.brand,
        default_language="zh-CN",
        created_by_account_id=context.account_id,
    )
    session.add(product)
    session.flush()
    for index, value in enumerate(observed, start=1):
        session.add(
            MasterVariant(
                organization_id=context.organization_id,
                business_space_id=context.business_space_id,
                product_id=product.id,
                sku_code=(
                    value.supplier_sku_id_observed
                    or f"{payload.product_code}-{index:03d}"
                ),
                option_values_json={
                    "source_sku_id": str(value.sku_id),
                    "source_attributes": value.attributes_json,
                },
            )
        )
    accepted = _sku_snapshot(observed)
    prices = [value.price_cny for value in observed if value.price_cny is not None]
    source_images = [
        str(value)
        for value in session.scalars(
            select(Asset.source_url_canonical)
            .where(
                Asset.snapshot_id == snapshot.id,
                Asset.source_url_canonical.is_not(None),
            )
            .order_by(Asset.kind, Asset.created_at, Asset.id)
        )
        if value
    ]
    source_specifications: dict[str, object] = {}
    for accepted_item in accepted:
        attributes = accepted_item.get("attributes")
        if not isinstance(attributes, list):
            continue
        for attribute in attributes:
            if isinstance(attribute, dict) and attribute.get("name") and attribute.get("value") is not None:
                source_specifications.setdefault(str(attribute["name"]), attribute["value"])
    manifest_title = snapshot.manifest_json.get("title") or snapshot.manifest_json.get("title_zh") or snapshot.manifest_json.get("subject")
    source = ProductSource(
        organization_id=context.organization_id,
        business_space_id=context.business_space_id,
        product_id=product.id,
        source_type="1688",
        external_id=source_product.supplier_product_id,
        url=source_product.canonical_product_url,
        is_primary=True,
        purchase_price=min(prices) if prices else None,
        currency="CNY",
        source_snapshot_json={
            "priority": 1,
            "source_product_id": str(source_product.id),
            "accepted_snapshot_id": str(snapshot.id),
            "current_snapshot_id": str(snapshot.id),
            "semantic_digest": snapshot.semantic_digest,
            "accepted_skus": accepted,
            "current_skus": accepted,
            "differences": [],
        },
        business_data_json={
            "title": str(manifest_title or payload.name),
            "priority": 1,
            "images": source_images,
            "specifications": source_specifications,
            "accepted_skus": accepted,
        },
    )
    session.add(source)
    _revision(
        session,
        context,
        product,
        "REAL_1688_SNAPSHOT_CLAIMED",
        {
            "source_product_id": str(source_product.id),
            "snapshot_id": str(snapshot.id),
            "semantic_digest": snapshot.semantic_digest,
            "variant_count": len(observed),
        },
    )
    session.flush()
    return _product_view(session, product)


@merchandising_router.post(
    "/products/self-owned/batch", status_code=status.HTTP_201_CREATED
)
def create_self_owned_batch(
    payload: SelfOwnedBatchCreate, context: WriteContext, session: Db
) -> dict[str, object]:
    created: list[dict[str, object]] = []
    for item in payload.products:
        product = MasterProduct(
            organization_id=context.organization_id,
            business_space_id=context.business_space_id,
            product_code=item.product_code,
            name=item.name,
            brand=item.brand,
            default_language=item.default_language,
            created_by_account_id=context.account_id,
        )
        session.add(product)
        session.flush()
        for variant in item.variants:
            session.add(
                MasterVariant(
                    organization_id=context.organization_id,
                    business_space_id=context.business_space_id,
                    product_id=product.id,
                    sku_code=variant.sku_code,
                    option_values_json=variant.option_values,
                    barcode=variant.barcode,
                )
            )
        source = ProductSource(
            organization_id=context.organization_id,
            business_space_id=context.business_space_id,
            product_id=product.id,
            source_type="SELF_OWNED",
            external_id=f"self:{product.product_code}",
            supplier_name=item.supplier_name,
            is_primary=True,
            purchase_price=item.purchase_price,
            currency=item.currency.upper(),
            source_snapshot_json={
                "priority": 1,
                "origin": "SELF_OWNED",
                "weight_g": str(item.weight_g) if item.weight_g is not None else None,
            },
            business_data_json={
                "title": item.name,
                "priority": 1,
                "weight_g": str(item.weight_g) if item.weight_g is not None else None,
                "images": [],
                "specifications": {},
            },
        )
        session.add(source)
        _revision(
            session,
            context,
            product,
            "SELF_OWNED_PRODUCT_CREATED",
            {"source_id": str(source.id), "variant_count": len(item.variants)},
        )
        session.flush()
        created.append(_product_view(session, product))
    return {"items": created, "total": len(created)}


@merchandising_router.get("/ozon/categories")
def search_ozon_categories(
    request: Request,
    context: ReadContext,
    query: Annotated[str, Query(min_length=2, max_length=120)],
) -> dict[str, object]:
    del context
    try:
        items = list(_ozon_client(request).search_categories(query=query))
    except OzonReadError as error:
        raise ApiError(
            status_code=status.HTTP_502_BAD_GATEWAY,
            code=error.code,
            message="Ozon 类目树暂时不可用，请稍后重试",
        ) from error
    return {"items": items, "total": len(items), "external_write": False}


@merchandising_router.get("/products")
def list_products(context: ReadContext, session: Db) -> dict[str, object]:
    items = list(session.scalars(select(MasterProduct).where(
        MasterProduct.organization_id == context.organization_id,
        MasterProduct.business_space_id == context.business_space_id,
    ).order_by(MasterProduct.updated_at.desc())))
    return {"items": [_product_view(session, item) for item in items], "total": len(items)}


@merchandising_router.get("/products/intake-candidates")
def list_intake_candidates(context: ReadContext, session: Db) -> dict[str, object]:
    source_products = list(
        session.scalars(
            select(SourceProduct).where(
                SourceProduct.account_id == context.account_id,
                SourceProduct.organization_id == context.organization_id,
            ).order_by(SourceProduct.updated_at.desc())
        )
    )
    claimed_products = {
        external_id: str(product_id)
        for external_id, product_id in session.execute(
            select(ProductSource.external_id, ProductSource.product_id).where(
                ProductSource.organization_id == context.organization_id,
                ProductSource.business_space_id == context.business_space_id,
                ProductSource.source_type == "1688",
            )
        )
    }
    items: list[dict[str, object]] = []
    for source_product in source_products:
        snapshot = session.scalar(
            select(CaptureSnapshot).where(
                CaptureSnapshot.account_id == context.account_id,
                CaptureSnapshot.source_product_id == source_product.id,
                CaptureSnapshot.status == SnapshotStatus.CONFIRMED,
            ).order_by(CaptureSnapshot.confirmed_at.desc(), CaptureSnapshot.created_at.desc())
        )
        if snapshot is None:
            continue
        manifest = snapshot.manifest_json
        title_value = (
            manifest.get("title")
            or manifest.get("title_zh")
            or manifest.get("subject")
            or manifest.get("name")
        )
        title = str(title_value) if title_value else f"1688 商品 {source_product.supplier_product_id}"
        sku_count = session.scalar(
            select(func.count()).select_from(SnapshotSku).where(
                SnapshotSku.account_id == context.account_id,
                SnapshotSku.snapshot_id == snapshot.id,
            )
        ) or 0
        items.append(
            {
                "source_product_id": str(source_product.id),
                "snapshot_id": str(snapshot.id),
                "supplier_product_id": source_product.supplier_product_id,
                "url": source_product.canonical_product_url,
                "title": title,
                "thumbnail_url": _snapshot_thumbnail(session, snapshot),
                "sku_count": sku_count,
                "confirmed_at": snapshot.confirmed_at.isoformat() if snapshot.confirmed_at else None,
                "claimed": source_product.supplier_product_id in claimed_products,
                "claimed_master_product_id": claimed_products.get(
                    source_product.supplier_product_id
                ),
            }
        )
    return {"items": items, "total": len(items)}


@merchandising_router.get("/products/{product_id}")
def get_product(product_id: UUID, context: ReadContext, session: Db) -> dict[str, object]:
    return _product_view(session, _product(session, context, product_id))


@merchandising_router.patch("/products/{product_id}")
def update_product(
    product_id: UUID, payload: ProductUpdate, context: WriteContext, session: Db
) -> dict[str, object]:
    product = _product(session, context, product_id)
    if product.row_version != payload.expected_row_version:
        raise ApiError(
            status_code=409,
            code="ROW_VERSION_CONFLICT",
            message="商品已被其他成员更新，请刷新后重试",
        )
    before = {"name": product.name, "brand": product.brand, "status": product.status}
    if payload.name is not None:
        product.name = payload.name
    if "brand" in payload.model_fields_set:
        product.brand = payload.brand
    if payload.status is not None:
        product.status = payload.status
    product.row_version += 1
    _revision(
        session,
        context,
        product,
        "PRODUCT_UPDATED",
        {
            "before": before,
            "after": {"name": product.name, "brand": product.brand, "status": product.status},
            "row_version": product.row_version,
        },
    )
    session.flush()
    return _product_view(session, product)


@merchandising_router.post(
    "/products/{product_id}/variants", status_code=status.HTTP_201_CREATED
)
def add_variant(
    product_id: UUID, payload: VariantInput, context: WriteContext, session: Db
) -> dict[str, object]:
    product = _product(session, context, product_id)
    variant = MasterVariant(
        organization_id=context.organization_id,
        business_space_id=context.business_space_id,
        product_id=product.id,
        sku_code=payload.sku_code,
        option_values_json=payload.option_values,
        barcode=payload.barcode,
    )
    session.add(variant)
    product.row_version += 1
    _revision(
        session,
        context,
        product,
        "VARIANT_ADDED",
        {"sku_code": payload.sku_code, "row_version": product.row_version},
    )
    session.flush()
    return {
        "id": str(variant.id),
        "sku_code": variant.sku_code,
        "option_values": variant.option_values_json,
        "barcode": variant.barcode,
        "status": variant.status,
    }


@merchandising_router.post("/products/{product_id}/sources", status_code=status.HTTP_201_CREATED)
def add_source(product_id: UUID, payload: SourceCreate, context: WriteContext, session: Db) -> dict[str, object]:
    product = _product(session, context, product_id)
    if payload.is_primary:
        for item in session.scalars(select(ProductSource).where(ProductSource.product_id == product.id)):
            item.is_primary = False
    source_images_value = payload.source_snapshot.get("images", [])
    source_specifications_value = payload.source_snapshot.get("specifications", {})
    source = ProductSource(
        organization_id=context.organization_id, business_space_id=context.business_space_id,
        product_id=product.id, source_type=payload.source_type, external_id=payload.external_id,
        url=payload.url, supplier_name=payload.supplier_name, is_primary=payload.is_primary,
        purchase_price=payload.purchase_price, currency=payload.currency,
        source_snapshot_json={**payload.source_snapshot, "priority": payload.priority},
        business_data_json={
            "title": str(payload.source_snapshot.get("source_title") or product.name),
            "priority": payload.priority,
            "images": list(source_images_value)
            if isinstance(source_images_value, list)
            else [],
            "specifications": dict(source_specifications_value)
            if isinstance(source_specifications_value, dict)
            else {},
        },
    )
    session.add(source)
    _revision(session, context, product, "SOURCE_BOUND", {"source_type": payload.source_type, "external_id": payload.external_id})
    session.flush()
    return _source_view(source)


def _scoped_source(
    session: Session,
    context: TenantContext,
    product_id: UUID,
    source_id: UUID,
) -> ProductSource:
    item = session.scalar(
        select(ProductSource).where(
            ProductSource.id == source_id,
            ProductSource.product_id == product_id,
            ProductSource.organization_id == context.organization_id,
            ProductSource.business_space_id == context.business_space_id,
        )
    )
    if item is None:
        raise ApiError(status_code=404, code="RESOURCE_NOT_FOUND", message="货源不存在")
    return item


@merchandising_router.patch("/products/{product_id}/sources/{source_id}")
def update_source(
    product_id: UUID,
    source_id: UUID,
    payload: SourceUpdate,
    context: WriteContext,
    session: Db,
) -> dict[str, object]:
    product = _product(session, context, product_id)
    source = _scoped_source(session, context, product_id, source_id)
    if source.row_version != payload.expected_row_version:
        raise ApiError(
            status_code=409,
            code="ROW_VERSION_CONFLICT",
            message="货源已被其他成员更新，请刷新后重试",
        )
    before = {
        "url": source.url,
        "supplier_name": source.supplier_name,
        "purchase_price": str(source.purchase_price) if source.purchase_price is not None else None,
        "currency": source.currency,
        **source.business_data_json,
    }
    business = dict(source.business_data_json)
    for field in ("title", "weight_g", "dimensions_cm", "images", "specifications", "priority"):
        if field in payload.model_fields_set:
            value = getattr(payload, field)
            if isinstance(value, Decimal):
                business[field] = str(value)
            elif isinstance(value, dict):
                business[field] = {
                    str(key): str(item) if isinstance(item, Decimal) else item
                    for key, item in value.items()
                }
            else:
                business[field] = value
    if "url" in payload.model_fields_set:
        source.url = payload.url
    if "supplier_name" in payload.model_fields_set:
        source.supplier_name = payload.supplier_name
    if "purchase_price" in payload.model_fields_set:
        source.purchase_price = payload.purchase_price
    if payload.currency is not None:
        source.currency = payload.currency.upper()
    source.business_data_json = business
    source.row_version += 1
    snapshot = {
        "url": source.url,
        "supplier_name": source.supplier_name,
        "purchase_price": str(source.purchase_price) if source.purchase_price is not None else None,
        "currency": source.currency,
        **business,
    }
    session.add(
        ProductSourceRevision(
            organization_id=context.organization_id,
            business_space_id=context.business_space_id,
            source_id=source.id,
            version=source.row_version,
            snapshot_json=snapshot,
            actor_account_id=context.account_id,
        )
    )
    product.row_version += 1
    _revision(
        session,
        context,
        product,
        "SOURCE_BUSINESS_DATA_UPDATED",
        {"source_id": str(source.id), "before": before, "after": snapshot},
    )
    _mark_packages_stale(session, product.id, "SOURCE_CHANGED")
    session.flush()
    return _source_view(source)


@merchandising_router.get("/products/{product_id}/sources/{source_id}/revisions")
def list_source_revisions(
    product_id: UUID,
    source_id: UUID,
    context: ReadContext,
    session: Db,
) -> dict[str, object]:
    _product(session, context, product_id)
    _scoped_source(session, context, product_id, source_id)
    items = list(
        session.scalars(
            select(ProductSourceRevision)
            .where(
                ProductSourceRevision.source_id == source_id,
                ProductSourceRevision.organization_id == context.organization_id,
                ProductSourceRevision.business_space_id == context.business_space_id,
            )
            .order_by(ProductSourceRevision.version.desc())
        )
    )
    return {
        "items": [
            {
                "id": str(item.id),
                "version": item.version,
                "snapshot": item.snapshot_json,
                "actor_account_id": str(item.actor_account_id),
                "created_at": item.created_at.isoformat(),
            }
            for item in items
        ],
        "total": len(items),
    }


def _automation_source(product: MasterProduct, source: ProductSource) -> dict[str, object]:
    source_data = dict(source.source_snapshot_json)
    source_data.update(source.business_data_json)
    source_data.update(
        {
            "master_product_name": product.name,
            "brand": product.brand,
            "supplier_name": source.supplier_name,
            "purchase_price": str(source.purchase_price) if source.purchase_price is not None else None,
            "currency": source.currency,
            "source_url": source.url,
        }
    )
    return source_data


def _queue_market_image_job(
    *, session: Session, request: Request, context: TenantContext,
    primary: ProductSource, source_images: list[str], idempotency_key: str,
) -> dict[str, object]:
    if not source_images:
        return {"status": "BLOCKED", "code": "SOURCE_IMAGE_REQUIRED", "source_image_count": 0}
    source_product_id_raw = primary.source_snapshot_json.get("source_product_id")
    try:
        source_product_id = UUID(str(source_product_id_raw))
    except (TypeError, ValueError, AttributeError):
        return {
            "status": "WAITING_SOURCE_LINK",
            "code": "CATALOG_SOURCE_PRODUCT_REQUIRED",
            "source_image_count": len(source_images),
        }
    package = session.scalar(
        select(ContentPackage)
        .where(
            ContentPackage.account_id == context.account_id,
            ContentPackage.source_product_id == source_product_id,
        )
        .order_by(ContentPackage.created_at.desc())
    )
    if package is None:
        return {
            "status": "WAITING_CONTENT_REVIEW",
            "code": "FROZEN_CONTENT_PACKAGE_REQUIRED",
            "source_image_count": len(source_images),
        }
    settings = request.app.state.settings
    configured = bool(
        settings.ai_image_enabled
        and settings.ai_image_base_url
        and settings.ai_image_api_key.get_secret_value()
        and settings.ai_image_model
    )
    if not configured:
        return {
            "status": "FAILED_RECOVERABLE",
            "code": "AI_IMAGE_PROVIDER_DISABLED",
            "content_package_id": str(package.id),
            "source_image_count": len(source_images),
        }
    image_key = f"{idempotency_key}:market-main"
    existing = session.scalar(select(ImageGenerationJob).where(
        ImageGenerationJob.account_id == context.account_id,
        ImageGenerationJob.idempotency_key == image_key,
    ))
    if existing is None:
        quote = quote_image_request(
            profile=settings.ai_image_provider_profile,
            request_price_cny=settings.ai_image_request_price_cny,
            quantity=1,
            price_version=settings.ai_image_price_version,
        )
        existing = ImageGenerationJob(
            organization_id=context.organization_id,
            account_id=context.account_id,
            source_product_id=source_product_id,
            content_package_id=package.id,
            sku_id=None,
            image_type="MAIN",
            quantity=1,
            prompt=(
                "基于已审核事实与俄语内容包，为俄罗斯 Ozon 市场生成一张无中文、"
                "不改变产品结构、主体清晰且符合白底主图规范的商品主图。"
            ),
            prompt_version="market-ru-ozon-v1",
            provider_profile=settings.ai_image_provider_profile,
            provider_model=settings.ai_image_model,
            size="1024x1024",
            quality="medium",
            output_format="png",
            estimated_cost_microunits=quote.total_price_microunits,
            price_currency=quote.currency,
            price_version=quote.price_version,
            status="QUEUED",
            idempotency_key=image_key,
            created_by_account_id=context.account_id,
        )
        session.add(existing)
        session.flush()
    return {
        "status": existing.status,
        "job_id": str(existing.id),
        "content_package_id": str(package.id),
        "source_image_count": len(source_images),
        "estimated_cost_microunits": existing.estimated_cost_microunits,
        "currency": existing.price_currency,
        "recoverable": True,
        "external_write": False,
    }


@merchandising_router.post("/products/{product_id}/automation-draft")
@merchandising_router.post("/products/{product_id}/automation-runs")
def generate_automation_draft(
    product_id: UUID,
    payload: ProductAutomationGenerate,
    request: Request,
    context: WriteContext,
    session: Db,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ] = None,
) -> dict[str, object]:
    product = _product(session, context, product_id)
    primary = session.scalar(
        select(ProductSource).where(
            ProductSource.product_id == product.id,
            ProductSource.is_primary.is_(True),
        )
    )
    if primary is None:
        raise ApiError(status_code=409, code="PRIMARY_SOURCE_REQUIRED", message="必须先确认主货源")
    effective_key = idempotency_key or f"automation-{uuid4()}"
    request_document = {
        **payload.model_dump(mode="json"),
        "product_id": str(product.id),
        "source_id": str(primary.id),
        "source_version": primary.row_version,
    }
    request_digest = hashlib.sha256(
        json.dumps(request_document, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    existing_run = session.scalar(
        select(ProductProductionJob).where(
            ProductProductionJob.organization_id == context.organization_id,
            ProductProductionJob.business_space_id == context.business_space_id,
            ProductProductionJob.idempotency_key == effective_key,
        )
    )
    if existing_run is not None:
        if existing_run.request_digest != request_digest:
            raise ApiError(status_code=409, code="IDEMPOTENCY_KEY_REUSED", message="幂等键已用于不同的自动生产版本")
        return {
            "row_version": product.row_version,
            "automation": product.automation_json,
            "automation_run": _production_job_view(session, existing_run),
            "external_write": False,
        }
    automation_run = ProductProductionJob(
        organization_id=context.organization_id,
        business_space_id=context.business_space_id,
        action="AUTOMATE_PRODUCT",
        status="RUNNING",
        idempotency_key=effective_key,
        request_digest=request_digest,
        parameters_json=request_document,
        requested_count=1,
        actor_account_id=context.account_id,
    )
    session.add(automation_run)
    session.flush()
    source_document = _automation_source(product, primary)
    settings = request.app.state.settings
    source_images_value = source_document.get("images", [])
    source_images = (
        [str(value) for value in source_images_value if str(value).strip()]
        if isinstance(source_images_value, list)
        else []
    )
    initial_steps: dict[str, object] = {
        "SOURCE_NORMALIZATION": {
            "status": "COMPLETED",
            "source_id": str(primary.id),
            "source_version": primary.row_version,
        },
        "CATEGORY_SUGGESTION": {"status": "PENDING"},
        "CONTENT_GENERATION": {"status": "RUNNING"},
        "IMAGE_GENERATION": {"status": "PENDING"},
        "PRICING": {"status": "WAITING_INPUT"},
    }
    state: dict[str, object] = {
        **product.automation_json,
        "platform": payload.platform,
        "target_locale": payload.target_locale,
        "target_market": payload.target_market,
        "source_version": primary.row_version,
        "source_title": str(source_document.get("title") or product.name),
        "source_images": source_images,
        "content_status": "RUNNING",
        "image_status": "PENDING_GENERATION",
        "steps": initial_steps,
    }
    if not settings.ai_content_enabled:
        state.update(
            {
                "content_status": "FAILED_RECOVERABLE",
                "content_error_code": "AI_CONTENT_PROVIDER_DISABLED",
                "steps": {
                    **initial_steps,
                    "CONTENT_GENERATION": {
                        "status": "FAILED_RECOVERABLE",
                        "code": "AI_CONTENT_PROVIDER_DISABLED",
                    },
                    "CATEGORY_SUGGESTION": {
                        "status": "FAILED_RECOVERABLE",
                        "code": "AI_CONTENT_REQUIRED",
                    },
                    "IMAGE_GENERATION": {
                        "status": "WAITING_CONTENT_REVIEW",
                        "source_image_count": len(source_images),
                    },
                },
            }
        )
    else:
        provider = OpenAICompatibleContentProvider(
            base_url=settings.ai_content_base_url,
            api_key=settings.ai_content_api_key.get_secret_value(),
            model=settings.ai_content_model,
            timeout_seconds=settings.ai_content_timeout_seconds,
        )
        try:
            localized = provider.generate(source_document)
        except LocalizedContentError as error:
            state.update(
                {
                    "content_status": "FAILED_RECOVERABLE",
                    "content_error_code": error.code,
                    "steps": {
                        **initial_steps,
                        "CONTENT_GENERATION": {
                            "status": "FAILED_RECOVERABLE",
                            "code": error.code,
                        },
                        "CATEGORY_SUGGESTION": {
                            "status": "WAITING_CONTENT",
                            "code": "LOCALIZED_CATEGORY_QUERY_REQUIRED",
                        },
                    },
                }
            )
        else:
            category_step: dict[str, object]
            category_candidates: list[dict[str, object]] = []
            try:
                category_candidates = list(
                    _ozon_client(request).search_categories(
                        query=localized.category_query,
                        limit=10,
                    )
                )
            except (OzonReadError, ValueError) as error:
                category_step = {
                    "status": "FAILED_RECOVERABLE",
                    "code": error.code if isinstance(error, OzonReadError) else "CATEGORY_QUERY_INVALID",
                    "query": localized.category_query,
                }
            else:
                category_step = {
                    "status": "COMPLETED" if category_candidates else "NEEDS_REVIEW",
                    "query": localized.category_query,
                    "candidate_count": len(category_candidates),
                    "auto_commit": False,
                }
            state.update(
                {
                    "content_status": "GENERATED",
                    "content_error_code": None,
                    "title": localized.title,
                    "bullet_points": list(localized.bullet_points),
                    "description": localized.description,
                    "localized_specifications": localized.specifications,
                    "category_query": localized.category_query,
                    "category_candidates": category_candidates,
                    "provider_model": settings.ai_content_model,
                    "manually_edited": False,
                    "steps": {
                        **initial_steps,
                        "CONTENT_GENERATION": {"status": "COMPLETED"},
                        "CATEGORY_SUGGESTION": category_step,
                        "IMAGE_GENERATION": {
                            "status": "WAITING_CONTENT_REVIEW",
                            "source_image_count": len(source_images),
                            "action": "CREATE_MARKET_IMAGE_JOB",
                        },
                    },
                }
            )
    image_step = _queue_market_image_job(
        session=session,
        request=request,
        context=context,
        primary=primary,
        source_images=source_images,
        idempotency_key=effective_key,
    )
    steps_value = state.get("steps")
    if isinstance(steps_value, dict):
        state["steps"] = {**steps_value, "IMAGE_GENERATION": image_step}
    state["image_status"] = str(image_step["status"])
    product.automation_json = state
    product.row_version += 1
    _revision(
        session,
        context,
        product,
        "AUTOMATION_DRAFT_GENERATED",
        {
            "source_id": str(primary.id),
            "source_version": primary.row_version,
            "content_status": state["content_status"],
            "external_write": False,
        },
    )
    _mark_packages_stale(session, product.id, "LOCALIZED_CONTENT_CHANGED")
    failed = state.get("content_status") == "FAILED_RECOVERABLE"
    session.add(
        ProductProductionJobItem(
            job_id=automation_run.id,
            sequence=1,
            requested_product_id=product.id,
            status="FAILED_RECOVERABLE" if failed else "SUCCEEDED",
            code=str(state.get("content_error_code") or "AUTOMATION_DRAFT_READY"),
            message="自动生产存在可恢复步骤" if failed else "自动生产草稿与后续任务已建立",
            output_json={"steps": state.get("steps", {}), "external_write": False},
        )
    )
    automation_run.succeeded_count = 0 if failed else 1
    automation_run.failed_count = 1 if failed else 0
    automation_run.status = "COMPLETED_WITH_ERRORS" if failed else "COMPLETED"
    automation_run.completed_at = datetime.now(UTC)
    session.flush()
    return {
        "row_version": product.row_version,
        "automation": state,
        "automation_run": _production_job_view(session, automation_run),
        "external_write": False,
    }


@merchandising_router.patch("/products/{product_id}/automation-draft")
def update_automation_draft(
    product_id: UUID,
    payload: ProductAutomationUpdate,
    context: WriteContext,
    session: Db,
) -> dict[str, object]:
    product = _product(session, context, product_id)
    if product.row_version != payload.expected_row_version:
        raise ApiError(status_code=409, code="ROW_VERSION_CONFLICT", message="商品已被其他成员更新")
    before = dict(product.automation_json)
    state = {
        **before,
        "content_status": "MANUALLY_EDITED",
        "title": payload.title,
        "bullet_points": payload.bullet_points,
        "description": payload.description,
        "image_urls": payload.image_urls,
        "image_status": "MANUALLY_EDITED" if payload.image_urls else before.get("image_status", "PENDING_GENERATION"),
        "manually_edited": True,
    }
    product.automation_json = state
    product.row_version += 1
    _revision(
        session,
        context,
        product,
        "AUTOMATION_DRAFT_MANUALLY_EDITED",
        {"before": before, "after": state, "external_write": False},
    )
    _mark_packages_stale(session, product.id, "LOCALIZED_CONTENT_CHANGED")
    session.flush()
    return {"row_version": product.row_version, "automation": state, "external_write": False}


@merchandising_router.post("/products/{product_id}/sources/{source_id}/refresh")
def refresh_1688_source(
    product_id: UUID,
    source_id: UUID,
    payload: Refresh1688Source,
    context: WriteContext,
    session: Db,
) -> dict[str, object]:
    product = _product(session, context, product_id)
    source = session.scalar(
        select(ProductSource).where(
            ProductSource.id == source_id,
            ProductSource.product_id == product.id,
            ProductSource.source_type == "1688",
        )
    )
    if source is None:
        raise ApiError(
            status_code=404,
            code="PRODUCT_SOURCE_NOT_FOUND",
            message="1688 货源不存在",
        )
    source_product_id = source.source_snapshot_json.get("source_product_id")
    try:
        catalog_product_id = UUID(str(source_product_id))
    except (TypeError, ValueError) as error:
        raise ApiError(
            status_code=409,
            code="SOURCE_CATALOG_LINK_MISSING",
            message="货源未关联真实 1688 商品",
        ) from error
    snapshot = session.scalar(
        select(CaptureSnapshot).where(
            CaptureSnapshot.id == payload.snapshot_id,
            CaptureSnapshot.source_product_id == catalog_product_id,
            CaptureSnapshot.account_id == context.account_id,
            CaptureSnapshot.status == SnapshotStatus.CONFIRMED,
        )
    )
    if snapshot is None:
        raise ApiError(
            status_code=404,
            code="CONFIRMED_1688_SNAPSHOT_NOT_FOUND",
            message="新的已确认 1688 快照不存在",
        )
    current = _sku_snapshot(_snapshot_skus(session, snapshot.id))
    accepted_value = source.source_snapshot_json.get("accepted_skus")
    accepted = list(accepted_value) if isinstance(accepted_value, list) else []
    accepted_by_id = {
        str(value.get("supplier_sku_id") or value.get("sku_id")): value
        for value in accepted
        if isinstance(value, dict)
    }
    current_by_id = {
        str(value.get("supplier_sku_id") or value.get("sku_id")): value
        for value in current
    }
    differences: list[dict[str, object]] = []
    for identity in sorted(set(accepted_by_id) | set(current_by_id)):
        before = accepted_by_id.get(identity)
        after = current_by_id.get(identity)
        if before != after:
            differences.append(
                {
                    "sku_identity": identity,
                    "change_type": (
                        "ADDED" if before is None else "REMOVED" if after is None else "CHANGED"
                    ),
                    "before": before,
                    "after": after,
                }
            )
    source.source_snapshot_json = {
        **source.source_snapshot_json,
        "current_snapshot_id": str(snapshot.id),
        "current_semantic_digest": snapshot.semantic_digest,
        "current_skus": current,
        "differences": differences,
    }
    if differences:
        _mark_packages_stale(session, product.id, "UPSTREAM_SOURCE_CHANGED")
    _revision(
        session,
        context,
        product,
        "SOURCE_DIFFERENCE_DETECTED",
        {
            "source_id": str(source.id),
            "snapshot_id": str(snapshot.id),
            "difference_count": len(differences),
            "master_overwritten": False,
        },
    )
    session.flush()
    return {
        "source": _source_view(source),
        "differences": differences,
        "master_overwritten": False,
    }


@merchandising_router.put("/products/{product_id}/platform-mappings/{platform}")
def upsert_mapping(
    product_id: UUID,
    platform: str,
    payload: PlatformMappingUpsert,
    request: Request,
    context: WriteContext,
    session: Db,
) -> dict[str, object]:
    product = _product(session, context, product_id)
    normalized = platform.upper()
    mapping = session.scalar(select(PlatformMapping).where(PlatformMapping.product_id == product.id, PlatformMapping.platform == normalized))
    if mapping is None:
        mapping = PlatformMapping(organization_id=context.organization_id, business_space_id=context.business_space_id, product_id=product.id, platform=normalized, category_id=payload.category_id)
        session.add(mapping)
    mapping.category_id = payload.category_id
    mapping.type_id = payload.type_id
    attribute_contract: list[dict[str, object]] = []
    required_attribute_ids = list(payload.required_attribute_ids)
    real_validation: dict[str, object] | None = None
    if normalized == "OZON" and payload.validate_with_ozon:
        if not payload.type_id or not payload.store_reference:
            raise ApiError(
                status_code=422,
                code="OZON_TARGET_REQUIRED",
                message="真实 Ozon 校验需要店铺、类目和商品类型",
            )
        try:
            client = _ozon_client(request)
            target = client.validate_target(
                store_reference=payload.store_reference,
                description_category_id=payload.category_id,
                type_id=payload.type_id,
            )
            attribute_contract = list(
                client.category_attributes(
                    description_category_id=payload.category_id,
                    type_id=payload.type_id,
                )
            )
        except OzonReadError as error:
            raise ApiError(
                status_code=422,
                code=error.code,
                message="Ozon 类目或属性只读校验失败",
            ) from error
        required_attribute_ids = [
            str(value["id"])
            for value in attribute_contract
            if value.get("is_required")
        ]
        real_validation = {
            "seller_id": target.seller_id,
            "category_name": target.category_name,
            "validated": True,
            "external_write": False,
        }
    mapping.attributes_json = {
        "values": payload.attributes,
        "required_attribute_ids": required_attribute_ids,
        "contract": attribute_contract,
        "real_validation": real_validation,
    }
    mapping.packaging_json = payload.packaging
    mapping.compliance_json = payload.compliance
    mapping.rule_version = payload.rule_version
    _revision(session, context, product, "PLATFORM_MAPPING_UPDATED", {"platform": normalized, "category_id": payload.category_id, "rule_version": payload.rule_version})
    session.flush()
    blockers: list[str] = []
    if not mapping.category_id:
        blockers.append("CATEGORY_REQUIRED")
    if normalized == "OZON" and not mapping.type_id:
        blockers.append("TYPE_REQUIRED")
    provided_ids = {str(value) for value in payload.attributes}
    missing = sorted(set(required_attribute_ids) - provided_ids)
    if missing:
        blockers.append("REQUIRED_ATTRIBUTES_MISSING")
    _mark_packages_stale(session, product.id, "PLATFORM_MAPPING_CHANGED")
    return {
        "id": str(mapping.id),
        "platform": normalized,
        "category_id": mapping.category_id,
        "type_id": mapping.type_id,
        "attributes": mapping.attributes_json,
        "packaging": mapping.packaging_json,
        "compliance": mapping.compliance_json,
        "readiness": {
            "ready": not blockers,
            "blockers": blockers,
            "missing_required_attribute_ids": missing,
            "real_validation": real_validation,
        },
    }


@merchandising_router.get("/pricing/policies/{platform}")
def get_pricing_policy(platform: str, context: ReadContext, session: Db) -> dict[str, object]:
    value = session.scalar(select(PricingPolicy).where(
        PricingPolicy.organization_id == context.organization_id,
        PricingPolicy.business_space_id == context.business_space_id,
        PricingPolicy.platform == platform.upper(),
    ))
    if value is None:
        raise ApiError(status_code=404, code="PRICING_POLICY_NOT_FOUND", message="定价模板不存在")
    return _pricing_policy_view(value)


@merchandising_router.put("/pricing/policies/{platform}")
def upsert_pricing_policy(
    platform: str, payload: PricingPolicyUpsert, context: WriteContext, session: Db
) -> dict[str, object]:
    normalized = platform.upper()
    value = session.scalar(select(PricingPolicy).where(
        PricingPolicy.organization_id == context.organization_id,
        PricingPolicy.business_space_id == context.business_space_id,
        PricingPolicy.platform == normalized,
    ))
    settings = _json_safe(payload.model_dump(exclude={"expected_row_version", "name"}))
    assert isinstance(settings, dict)
    if value is None:
        if payload.expected_row_version is not None:
            raise ApiError(status_code=409, code="ROW_VERSION_CONFLICT", message="定价模板版本冲突")
        value = PricingPolicy(
            organization_id=context.organization_id, business_space_id=context.business_space_id,
            platform=normalized, name=payload.name, settings_json=settings,
            row_version=1, updated_by_account_id=context.account_id,
        )
        session.add(value)
    else:
        if payload.expected_row_version != value.row_version:
            raise ApiError(status_code=409, code="ROW_VERSION_CONFLICT", message="定价模板版本冲突")
        value.name = payload.name
        value.settings_json = settings
        value.row_version += 1
        value.updated_by_account_id = context.account_id
    session.flush()
    return _pricing_policy_view(value)


@merchandising_router.get("/pricing/shipping-rates")
def list_shipping_rates(
    context: ReadContext, session: Db, platform: str = Query(default="OZON")
) -> dict[str, object]:
    values = list(session.scalars(select(ShippingRate).where(
        ShippingRate.organization_id == context.organization_id,
        ShippingRate.business_space_id == context.business_space_id,
        ShippingRate.platform == platform.upper(),
    ).order_by(ShippingRate.route_code)))
    return {"items": [_shipping_rate_view(value) for value in values], "total": len(values)}


@merchandising_router.post("/pricing/shipping-rates", status_code=status.HTTP_201_CREATED)
def create_shipping_rate(
    payload: ShippingRateUpsert, context: WriteContext, session: Db,
    platform: str = Query(default="OZON"),
) -> dict[str, object]:
    if payload.expected_row_version is not None:
        raise ApiError(status_code=409, code="ROW_VERSION_CONFLICT", message="新建路线不能指定版本")
    settings = _json_safe(payload.model_dump(exclude={"expected_row_version", "route_code", "name", "enabled"}))
    assert isinstance(settings, dict)
    value = ShippingRate(
        organization_id=context.organization_id, business_space_id=context.business_space_id,
        platform=platform.upper(), route_code=payload.route_code, name=payload.name,
        settings_json=settings, enabled=payload.enabled, row_version=1,
        updated_by_account_id=context.account_id,
    )
    session.add(value)
    session.flush()
    return _shipping_rate_view(value)


@merchandising_router.put("/pricing/shipping-rates/{rate_id}")
def update_shipping_rate(
    rate_id: UUID, payload: ShippingRateUpsert, context: WriteContext, session: Db
) -> dict[str, object]:
    value = session.scalar(select(ShippingRate).where(
        ShippingRate.id == rate_id,
        ShippingRate.organization_id == context.organization_id,
        ShippingRate.business_space_id == context.business_space_id,
    ))
    if value is None:
        raise ApiError(status_code=404, code="SHIPPING_RATE_NOT_FOUND", message="物流路线不存在")
    if payload.expected_row_version != value.row_version:
        raise ApiError(status_code=409, code="ROW_VERSION_CONFLICT", message="物流路线版本冲突")
    settings = _json_safe(payload.model_dump(exclude={"expected_row_version", "route_code", "name", "enabled"}))
    assert isinstance(settings, dict)
    value.route_code, value.name = payload.route_code, payload.name
    value.settings_json, value.enabled = settings, payload.enabled
    value.row_version += 1
    value.updated_by_account_id = context.account_id
    session.flush()
    return _shipping_rate_view(value)


@merchandising_router.get("/variants/{variant_id}/pricing-overrides/{platform}")
def get_pricing_override(
    variant_id: UUID, platform: str, context: ReadContext, session: Db
) -> dict[str, object]:
    value = session.scalar(select(PricingOverride).where(
        PricingOverride.variant_id == variant_id,
        PricingOverride.organization_id == context.organization_id,
        PricingOverride.business_space_id == context.business_space_id,
        PricingOverride.platform == platform.upper(),
    ))
    if value is None:
        raise ApiError(status_code=404, code="PRICING_OVERRIDE_NOT_FOUND", message="SKU 定价覆盖不存在")
    return _pricing_override_view(value)


@merchandising_router.put("/variants/{variant_id}/pricing-overrides/{platform}")
def upsert_pricing_override(
    variant_id: UUID, platform: str, payload: PricingOverrideUpsert,
    context: WriteContext, session: Db,
) -> dict[str, object]:
    variant = session.scalar(select(MasterVariant).where(
        MasterVariant.id == variant_id,
        MasterVariant.organization_id == context.organization_id,
        MasterVariant.business_space_id == context.business_space_id,
    ))
    if variant is None:
        raise ApiError(status_code=404, code="RESOURCE_NOT_FOUND", message="SKU 不存在")
    normalized = platform.upper()
    value = session.scalar(select(PricingOverride).where(
        PricingOverride.variant_id == variant_id,
        PricingOverride.organization_id == context.organization_id,
        PricingOverride.business_space_id == context.business_space_id,
        PricingOverride.platform == normalized,
    ))
    settings = _json_safe(payload.model_dump(exclude={"expected_row_version"}))
    assert isinstance(settings, dict)
    if value is None:
        if payload.expected_row_version is not None:
            raise ApiError(status_code=409, code="ROW_VERSION_CONFLICT", message="SKU 定价覆盖版本冲突")
        value = PricingOverride(
            organization_id=context.organization_id, business_space_id=context.business_space_id,
            variant_id=variant_id, platform=normalized, settings_json=settings,
            row_version=1, updated_by_account_id=context.account_id,
        )
        session.add(value)
    else:
        if payload.expected_row_version != value.row_version:
            raise ApiError(status_code=409, code="ROW_VERSION_CONFLICT", message="SKU 定价覆盖版本冲突")
        value.settings_json = settings
        value.row_version += 1
        value.updated_by_account_id = context.account_id
    _mark_packages_stale(session, variant.product_id, "PRICING_POLICY_CHANGED")
    session.flush()
    return _pricing_override_view(value)


@merchandising_router.post("/variants/{variant_id}/pricing-quotes", status_code=status.HTTP_201_CREATED)
def create_quote(variant_id: UUID, payload: PricingQuoteCreate, context: WriteContext, session: Db) -> dict[str, object]:
    variant = session.scalar(select(MasterVariant).where(
        MasterVariant.id == variant_id, MasterVariant.organization_id == context.organization_id,
        MasterVariant.business_space_id == context.business_space_id,
    ))
    if variant is None:
        raise ApiError(status_code=404, code="RESOURCE_NOT_FOUND", message="SKU 不存在")
    source = session.scalar(select(ProductSource).where(ProductSource.product_id == variant.product_id, ProductSource.is_primary.is_(True)))
    if source is None or source.purchase_price is None:
        raise ApiError(status_code=409, code="PRIMARY_SOURCE_COST_REQUIRED", message="主货源采购价缺失")
    effective_exchange_rate = payload.exchange_rate * (
        Decimal("1") + payload.exchange_fluctuation_rate
    )
    purchase_rub = source.purchase_price * effective_exchange_rate
    weight_kg = payload.weight_g / Decimal("1000")
    total_fixed_cost = (
        purchase_rub
        + payload.logistics_cost
        + payload.domestic_shipping_cost * effective_exchange_rate
        + payload.packaging_cost * effective_exchange_rate
        + payload.other_cost * effective_exchange_rate
        + payload.label_fee_cny * effective_exchange_rate
    )
    denominator = Decimal("1") - payload.platform_fee_rate - payload.target_margin_rate
    if denominator <= 0:
        raise ApiError(status_code=422, code="INVALID_PRICING_POLICY", message="费率与目标毛利之和必须小于 1")
    margin_price = total_fixed_cost / denominator
    profit_denominator = Decimal("1") - payload.platform_fee_rate
    if profit_denominator <= 0:
        raise ApiError(status_code=422, code="INVALID_PRICING_POLICY", message="平台费率必须小于 1")
    minimum_profit_price = (
        total_fixed_cost + payload.minimum_profit_cny * effective_exchange_rate
    ) / profit_denominator
    raw_recommended_price = max(margin_price, minimum_profit_price)
    step = payload.price_rounding_step
    price = (
        (raw_recommended_price / step).quantize(Decimal("1"), rounding=ROUND_UP) * step
    ).quantize(Decimal("0.01"))
    evaluated_price = payload.sale_price or price
    platform_fee = evaluated_price * payload.platform_fee_rate
    profit = evaluated_price - platform_fee - total_fixed_cost
    margin_rate = profit / evaluated_price
    profit_cny = profit / effective_exchange_rate
    profit_gate_enabled = payload.minimum_profit_cny > 0
    gate_passed = (
        margin_rate >= payload.minimum_margin_rate
        and (not profit_gate_enabled or profit_cny >= payload.minimum_profit_cny)
    )
    gate_blockers: list[str] = []
    if margin_rate < payload.minimum_margin_rate:
        gate_blockers.append("LOW_MARGIN_BLOCKED")
    if profit_gate_enabled and profit_cny < payload.minimum_profit_cny:
        gate_blockers.append("LOW_PROFIT_BLOCKED")
    calculation = {
        "pricing_template": payload.pricing_template,
        "purchase_cost_cny": f"{source.purchase_price:.2f}", "exchange_rate": str(payload.exchange_rate),
        "exchange_fluctuation_rate": str(payload.exchange_fluctuation_rate),
        "effective_exchange_rate": str(effective_exchange_rate),
        "purchase_cost_target": str(purchase_rub), "logistics_cost": str(payload.logistics_cost),
        "platform_fee_rate": str(payload.platform_fee_rate),
        "target_margin_rate": str(payload.target_margin_rate),
        "minimum_margin_rate": str(payload.minimum_margin_rate),
        "minimum_profit_cny": str(payload.minimum_profit_cny),
        "label_fee_cny": str(payload.label_fee_cny),
        "price_rounding_step": str(payload.price_rounding_step),
        "logistics_route_id": payload.logistics_route_id,
        "weight_g": str(payload.weight_g),
        "weight_kg": str(weight_kg),
        "domestic_shipping_cost_cny": str(payload.domestic_shipping_cost),
        "packaging_cost_cny": str(payload.packaging_cost),
        "other_cost_cny": str(payload.other_cost),
        "total_fixed_cost_target": str(total_fixed_cost),
        "evaluated_sale_price": str(evaluated_price),
        "platform_fee": str(platform_fee),
        "profit": str(profit),
        "profit_cny": str(profit_cny),
        "margin_rate": str(margin_rate),
        "gate": {
            "passed": gate_passed,
            "blockers": gate_blockers,
        },
    }
    quote = PricingQuote(
        organization_id=context.organization_id, business_space_id=context.business_space_id,
        variant_id=variant.id, platform=payload.platform.upper(), currency=payload.currency.upper(),
        recommended_price=price, calculation_json=calculation,
    )
    session.add(quote)
    product = _product(session, context, variant.product_id)
    _revision(session, context, product, "PRICING_QUOTED", {"variant_id": str(variant.id), "platform": quote.platform, "recommended_price": str(price)})
    session.flush()
    _mark_packages_stale(session, product.id, "PRICING_CHANGED")
    return {
        "id": str(quote.id),
        "variant_id": str(variant.id),
        "platform": quote.platform,
        "currency": quote.currency,
        "recommended_price": str(quote.recommended_price),
        "calculation": calculation,
        "gate": calculation["gate"],
    }


@merchandising_router.post("/products/{product_id}/listing-packages", status_code=status.HTTP_201_CREATED)
def create_listing_package(product_id: UUID, payload: ListingPackageCreate, context: WriteContext, session: Db) -> dict[str, object]:
    product = _product(session, context, product_id)
    variants = _variants(session, product.id)
    primary = session.scalar(select(ProductSource).where(ProductSource.product_id == product.id, ProductSource.is_primary.is_(True)))
    mapping = session.scalar(select(PlatformMapping).where(
        PlatformMapping.product_id == product.id,
        PlatformMapping.platform == payload.platform.upper(),
    ))
    quote_rows = (
        list(
            session.scalars(
                select(PricingQuote)
                .where(
                    PricingQuote.variant_id.in_([v.id for v in variants]),
                    PricingQuote.platform == payload.platform.upper(),
                )
                .order_by(PricingQuote.created_at, PricingQuote.id)
            )
        )
        if variants
        else []
    )
    quote_candidates_by_variant: dict[UUID, list[PricingQuote]] = {}
    for quote in quote_rows:
        quote_candidates_by_variant.setdefault(quote.variant_id, []).append(quote)
    quotes = []
    for candidates in quote_candidates_by_variant.values():
        passing = [value for value in candidates if _pricing_gate_passed(value)]
        quotes.append((passing or candidates)[-1])
    blockers: list[str] = []
    catalog_product_id_raw = (
        primary.source_snapshot_json.get("source_product_id") if primary else None
    )
    try:
        catalog_product_id = (
            UUID(str(catalog_product_id_raw)) if catalog_product_id_raw else None
        )
    except (TypeError, ValueError, AttributeError):
        # Historical/manual source snapshots are not guaranteed to carry a UUID.
        # Treat malformed linkage as an unavailable catalogue source so the
        # readiness gate reports a blocker instead of returning a 500 response.
        catalog_product_id = None
    content_package = None
    image_packages: list[ImageAssetPackage] = []
    if payload.content_package_id is not None:
        content_package = session.scalar(
            select(ContentPackage).where(
                ContentPackage.id == payload.content_package_id,
                ContentPackage.account_id == context.account_id,
            )
        )
        if (
            content_package is None
            or catalog_product_id is None
            or content_package.source_product_id != catalog_product_id
        ):
            blockers.append("CONTENT_PACKAGE_MISMATCH")
            content_package = None
    if payload.image_package_ids:
        image_packages = list(
            session.scalars(
                select(ImageAssetPackage).where(
                    ImageAssetPackage.id.in_(payload.image_package_ids),
                    ImageAssetPackage.account_id == context.account_id,
                )
            )
        )
        if (
            len(image_packages) != len(set(payload.image_package_ids))
            or catalog_product_id is None
            or any(
                package.source_product_id != catalog_product_id
                for package in image_packages
            )
        ):
            blockers.append("IMAGE_PACKAGE_MISMATCH")
            image_packages = []
    content_payload = content_package.payload_json if content_package else {}
    resolved_title = str(content_payload.get("title") or payload.title)
    resolved_description = str(content_payload.get("description") or payload.description)
    content_bullets = content_payload.get("bullets")
    resolved_bullets = (
        [str(value) for value in content_bullets]
        if isinstance(content_bullets, list)
        else payload.bullet_points
    )
    resolved_image_urls = (
        [f"guangxu-asset://{package.image_asset_id}" for package in image_packages]
        if image_packages
        else payload.image_urls
    )
    if primary is None:
        blockers.append("PRIMARY_SOURCE_REQUIRED")
    if mapping is None:
        blockers.append("PLATFORM_MAPPING_REQUIRED")
    elif mapping.platform == "OZON":
        attribute_state = mapping.attributes_json
        required_values = attribute_state.get("required_attribute_ids")
        required_ids = (
            {str(value) for value in required_values}
            if isinstance(required_values, list)
            else set()
        )
        attribute_values = attribute_state.get("values", {})
        provided_ids = (
            {str(value) for value in attribute_values}
            if isinstance(attribute_values, dict)
            else set()
        )
        if required_ids - provided_ids:
            blockers.append("REQUIRED_ATTRIBUTES_MISSING")
    if len(quotes) < len(variants):
        blockers.append("PRICING_QUOTE_REQUIRED")
    if any(not _pricing_gate_passed(quote) for quote in quotes):
        blockers.append("LOW_MARGIN_BLOCKED")
    if not resolved_title.strip():
        blockers.append("TITLE_REQUIRED")
    if not resolved_description.strip():
        blockers.append("DESCRIPTION_REQUIRED")
    if not resolved_image_urls:
        blockers.append("IMAGE_REQUIRED")
    if payload.content_failure_code:
        blockers.append(payload.content_failure_code)
    if payload.image_failure_code:
        blockers.append(payload.image_failure_code)
    dependency = {
        "product_id": str(product.id), "row_version": product.row_version,
        "source_id": str(primary.id) if primary else None,
        "mapping_id": str(mapping.id) if mapping else None,
        "pricing_quote_ids": sorted(str(q.id) for q in quotes),
        "content_package_id": str(content_package.id) if content_package else None,
        "content_package_digest": content_package.digest if content_package else None,
        "image_package_ids": sorted(str(package.id) for package in image_packages),
        "image_package_digests": sorted(package.digest for package in image_packages),
    }
    package_payload: dict[str, object] = {
        "product_code": product.product_code, "platform": payload.platform.upper(),
        "title": resolved_title, "description": resolved_description,
        "bullet_points": resolved_bullets, "image_urls": resolved_image_urls,
        "variants": [{"sku_code": v.sku_code, "option_values": v.option_values_json} for v in variants],
        "pricing": [{"variant_id": str(q.variant_id), "price": str(q.recommended_price), "currency": q.currency} for q in quotes],
        "category_id": mapping.category_id if mapping else None,
        "type_id": mapping.type_id if mapping else None,
        "attributes": (
            mapping.attributes_json.get("values", mapping.attributes_json)
            if mapping
            else {}
        ),
        "content_provider": payload.content_provider,
    }
    canonical = json.dumps({"payload": package_payload, "dependency": dependency}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(canonical).hexdigest()
    item = ListingReadyPackage(
        organization_id=context.organization_id, business_space_id=context.business_space_id,
        product_id=product.id, platform=payload.platform.upper(),
        status="PENDING_REVIEW" if not blockers else "BLOCKED", payload_json=package_payload,
        validation_json={"blockers": blockers}, dependency_snapshot_json=dependency,
        digest=digest, created_by_account_id=context.account_id,
    )
    session.add(item)
    _revision(session, context, product, "LISTING_PACKAGE_CREATED", {"platform": item.platform, "digest": digest, "status": item.status})
    session.flush()
    return {"id": str(item.id), "product_id": str(product.id), "platform": item.platform, "status": item.status, "payload": item.payload_json, "validation": item.validation_json, "dependency_snapshot": item.dependency_snapshot_json, "digest": item.digest, "external_write": False}


@merchandising_router.post("/listing-packages/{package_id}/review")
def review_listing_package(
    package_id: UUID,
    payload: ListingPackageReview,
    context: WriteContext,
    session: Db,
) -> dict[str, object]:
    item = session.scalar(
        select(ListingReadyPackage).where(
            ListingReadyPackage.id == package_id,
            ListingReadyPackage.organization_id == context.organization_id,
            ListingReadyPackage.business_space_id == context.business_space_id,
        )
    )
    if item is None:
        raise ApiError(
            status_code=404,
            code="RESOURCE_NOT_FOUND",
            message="待刊登商品包不存在",
        )
    if item.status != "PENDING_REVIEW":
        raise ApiError(
            status_code=409,
            code="PACKAGE_NOT_REVIEWABLE",
            message="仅待审核商品包可以审核",
        )
    if payload.decision == "REJECT" and not payload.reason.strip():
        raise ApiError(
            status_code=422,
            code="REVIEW_REASON_REQUIRED",
            message="驳回必须填写原因",
        )
    item.status = "APPROVED" if payload.decision == "APPROVE" else "REJECTED"
    validation = dict(item.validation_json)
    validation["review"] = {
        "decision": payload.decision,
        "reason": payload.reason.strip(),
        "reviewed_by": str(context.account_id),
        "reviewed_at": datetime.now(UTC).isoformat(),
    }
    item.validation_json = validation
    product = _product(session, context, item.product_id)
    _revision(
        session,
        context,
        product,
        "LISTING_PACKAGE_REVIEWED",
        {"package_id": str(item.id), "decision": payload.decision},
    )
    session.flush()
    return {
        "id": str(item.id),
        "status": item.status,
        "validation": item.validation_json,
        "external_write": False,
    }


@merchandising_router.get("/listing-packages")
def list_listing_packages(context: ReadContext, session: Db) -> dict[str, object]:
    items = list(session.scalars(select(ListingReadyPackage).where(
        ListingReadyPackage.organization_id == context.organization_id,
        ListingReadyPackage.business_space_id == context.business_space_id,
    ).order_by(ListingReadyPackage.created_at.desc())))
    return {
        "items": [
            {
                "id": str(item.id), "product_id": str(item.product_id),
                "platform": item.platform, "status": item.status,
                "validation": item.validation_json, "digest": item.digest,
                "payload": item.payload_json,
                "dependency_snapshot": item.dependency_snapshot_json,
                "frozen_at": item.frozen_at.isoformat() if item.frozen_at else None,
                "created_at": item.created_at.isoformat(),
                "external_write": False,
            }
            for item in items
        ],
        "total": len(items),
    }


@merchandising_router.post("/listing-packages/{package_id}/freeze")
def freeze_listing_package(
    package_id: UUID, context: WriteContext, session: Db
) -> dict[str, object]:
    item = session.scalar(select(ListingReadyPackage).where(
        ListingReadyPackage.id == package_id,
        ListingReadyPackage.organization_id == context.organization_id,
        ListingReadyPackage.business_space_id == context.business_space_id,
    ))
    if item is None:
        raise ApiError(status_code=404, code="RESOURCE_NOT_FOUND", message="待刊登包不存在")
    if item.status != "APPROVED":
        raise ApiError(status_code=409, code="PACKAGE_NOT_READY", message="仅就绪商品包可以冻结")
    item.status = "FROZEN"
    item.frozen_at = datetime.now(UTC)
    product = _product(session, context, item.product_id)
    _revision(session, context, product, "LISTING_PACKAGE_FROZEN", {"digest": item.digest})
    session.flush()
    return {
        "id": str(item.id), "status": item.status, "digest": item.digest,
        "frozen_at": item.frozen_at.isoformat(), "external_write": False,
    }


@merchandising_router.post("/listing-packages/{package_id}/ozon-dry-run")
def run_merchandising_ozon_dry_run(
    package_id: UUID,
    payload: MerchandisingDryRunCreate,
    request: Request,
    context: WriteContext,
    session: Db,
) -> dict[str, object]:
    item = session.scalar(
        select(ListingReadyPackage).where(
            ListingReadyPackage.id == package_id,
            ListingReadyPackage.organization_id == context.organization_id,
            ListingReadyPackage.business_space_id == context.business_space_id,
        )
    )
    if item is None:
        raise ApiError(
            status_code=404,
            code="RESOURCE_NOT_FOUND",
            message="待刊登商品包不存在",
        )
    if item.status != "FROZEN":
        raise ApiError(
            status_code=409,
            code="PACKAGE_NOT_FROZEN",
            message="仅冻结后的商品包可以运行 Ozon dry-run",
        )
    package = item.payload_json
    checks: list[dict[str, object]] = []

    def add_check(field: str, passed: bool, code: str) -> None:
        checks.append(
            {
                "field": field,
                "passed": passed,
                "code": "OK" if passed else code,
                "severity": "INFO" if passed else "BLOCKING",
            }
        )

    add_check("name", bool(str(package.get("title", "")).strip()), "OZON_TITLE_REQUIRED")
    add_check(
        "description",
        bool(str(package.get("description", "")).strip()),
        "OZON_DESCRIPTION_REQUIRED",
    )
    add_check("images", bool(package.get("image_urls")), "OZON_IMAGE_REQUIRED")
    add_check("category_id", bool(package.get("category_id")), "OZON_CATEGORY_REQUIRED")
    add_check("type_id", bool(package.get("type_id")), "OZON_TYPE_REQUIRED")
    add_check("attributes", bool(package.get("attributes")), "OZON_ATTRIBUTES_REQUIRED")
    add_check("price", bool(package.get("pricing")), "OZON_PRICE_REQUIRED")
    try:
        target = _ozon_client(request).validate_target(
            store_reference=payload.store_reference,
            description_category_id=str(package.get("category_id", "")),
            type_id=str(package.get("type_id", "")),
        )
    except OzonReadError as error:
        checks.append(
            {
                "field": "ozon_target",
                "passed": False,
                "code": error.code,
                "severity": "BLOCKING",
            }
        )
        target_view = None
    else:
        checks.append(
            {
                "field": "ozon_target",
                "passed": True,
                "code": "OZON_TARGET_READ_VERIFIED",
                "severity": "INFO",
            }
        )
        target_view = {
            "seller_id": target.seller_id,
            "category_name": target.category_name,
            "description_category_id": target.description_category_id,
            "type_id": target.type_id,
        }
    passed = not any(value["severity"] == "BLOCKING" for value in checks)
    result: dict[str, object] = {
        "mode": "DRY_RUN",
        "status": "READY" if passed else "BLOCKED",
        "package_id": str(item.id),
        "field_results": checks,
        "ozon_read_validation": target_view,
        "external_write": False,
        "write_endpoint_calls": 0,
    }
    validation = dict(item.validation_json)
    validation["last_ozon_dry_run"] = result
    item.validation_json = validation
    _revision(
        session,
        context,
        _product(session, context, item.product_id),
        "OZON_DRY_RUN_EXECUTED",
        {
            "package_id": str(item.id),
            "status": result["status"],
            "external_write": False,
            "write_endpoint_calls": 0,
        },
    )
    session.flush()
    return result
