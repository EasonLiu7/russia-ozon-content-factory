from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal, ROUND_UP
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.accounts.router import ApiError, get_database_session
from app.modules.merchandising.models import (
    ListingReadyPackage, MasterProduct, MasterVariant, PlatformMapping,
    PricingQuote, ProductRevision, ProductSource,
)
from app.modules.merchandising.schemas import (
    ListingPackageCreate, PlatformMappingUpsert, PricingQuoteCreate,
    ProductCreate, ProductUpdate, SourceCreate, VariantInput,
)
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
    return {
        "id": str(item.id), "source_type": item.source_type, "external_id": item.external_id,
        "url": item.url, "supplier_name": item.supplier_name, "is_primary": item.is_primary,
        "purchase_price": str(item.purchase_price) if item.purchase_price is not None else None,
        "currency": item.currency, "source_snapshot": item.source_snapshot_json,
    }


def _product_view(session: Session, product: MasterProduct) -> dict[str, object]:
    variants = _variants(session, product.id)
    revisions = list(session.scalars(select(ProductRevision).where(ProductRevision.product_id == product.id).order_by(ProductRevision.created_at)))
    sources = list(session.scalars(select(ProductSource).where(ProductSource.product_id == product.id)))
    mappings = list(session.scalars(select(PlatformMapping).where(PlatformMapping.product_id == product.id)))
    packages = list(session.scalars(select(ListingReadyPackage).where(ListingReadyPackage.product_id == product.id)))
    return {
        "id": str(product.id), "product_code": product.product_code, "name": product.name,
        "brand": product.brand, "default_language": product.default_language,
        "status": product.status, "row_version": product.row_version,
        "variants": [{"id": str(v.id), "sku_code": v.sku_code, "option_values": v.option_values_json, "barcode": v.barcode, "status": v.status} for v in variants],
        "sources": [_source_view(s) for s in sources],
        "platform_mappings": [{"platform": m.platform, "category_id": m.category_id, "type_id": m.type_id} for m in mappings],
        "revisions": [{"id": str(r.id), "revision_type": r.revision_type, "snapshot": r.snapshot_json} for r in revisions],
        "readiness": {
            "has_primary_source": any(s.is_primary for s in sources),
            "mapped_platforms": [m.platform for m in mappings],
            "listing_ready": any(p.status in {"READY", "FROZEN"} for p in packages),
        },
    }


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


@merchandising_router.get("/products")
def list_products(context: ReadContext, session: Db) -> dict[str, object]:
    items = list(session.scalars(select(MasterProduct).where(
        MasterProduct.organization_id == context.organization_id,
        MasterProduct.business_space_id == context.business_space_id,
    ).order_by(MasterProduct.updated_at.desc())))
    return {"items": [_product_view(session, item) for item in items], "total": len(items)}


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
    source = ProductSource(
        organization_id=context.organization_id, business_space_id=context.business_space_id,
        product_id=product.id, source_type=payload.source_type, external_id=payload.external_id,
        url=payload.url, supplier_name=payload.supplier_name, is_primary=payload.is_primary,
        purchase_price=payload.purchase_price, currency=payload.currency,
        source_snapshot_json=payload.source_snapshot,
    )
    session.add(source)
    _revision(session, context, product, "SOURCE_BOUND", {"source_type": payload.source_type, "external_id": payload.external_id})
    session.flush()
    return _source_view(source)


@merchandising_router.put("/products/{product_id}/platform-mappings/{platform}")
def upsert_mapping(product_id: UUID, platform: str, payload: PlatformMappingUpsert, context: WriteContext, session: Db) -> dict[str, object]:
    product = _product(session, context, product_id)
    normalized = platform.upper()
    mapping = session.scalar(select(PlatformMapping).where(PlatformMapping.product_id == product.id, PlatformMapping.platform == normalized))
    if mapping is None:
        mapping = PlatformMapping(organization_id=context.organization_id, business_space_id=context.business_space_id, product_id=product.id, platform=normalized, category_id=payload.category_id)
        session.add(mapping)
    mapping.category_id = payload.category_id
    mapping.type_id = payload.type_id
    mapping.attributes_json = payload.attributes
    mapping.packaging_json = payload.packaging
    mapping.compliance_json = payload.compliance
    mapping.rule_version = payload.rule_version
    _revision(session, context, product, "PLATFORM_MAPPING_UPDATED", {"platform": normalized, "category_id": payload.category_id, "rule_version": payload.rule_version})
    session.flush()
    blockers = []
    if not mapping.category_id:
        blockers.append("CATEGORY_REQUIRED")
    if normalized == "OZON" and not mapping.type_id:
        blockers.append("TYPE_REQUIRED")
    return {"id": str(mapping.id), "platform": normalized, "category_id": mapping.category_id, "type_id": mapping.type_id, "attributes": mapping.attributes_json, "packaging": mapping.packaging_json, "compliance": mapping.compliance_json, "readiness": {"ready": not blockers, "blockers": blockers}}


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
    purchase_rub = source.purchase_price * payload.exchange_rate
    denominator = Decimal("1") - payload.platform_fee_rate - payload.target_margin_rate
    if denominator <= 0:
        raise ApiError(status_code=422, code="INVALID_PRICING_POLICY", message="费率与目标毛利之和必须小于 1")
    price = ((purchase_rub + payload.logistics_cost) / denominator).quantize(Decimal("0.01"), rounding=ROUND_UP)
    calculation = {
        "purchase_cost_cny": f"{source.purchase_price:.2f}", "exchange_rate": str(payload.exchange_rate),
        "purchase_cost_target": str(purchase_rub), "logistics_cost": str(payload.logistics_cost),
        "platform_fee_rate": str(payload.platform_fee_rate), "target_margin_rate": str(payload.target_margin_rate),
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
    return {"id": str(quote.id), "variant_id": str(variant.id), "platform": quote.platform, "currency": quote.currency, "recommended_price": str(quote.recommended_price), "calculation": calculation}


@merchandising_router.post("/products/{product_id}/listing-packages", status_code=status.HTTP_201_CREATED)
def create_listing_package(product_id: UUID, payload: ListingPackageCreate, context: WriteContext, session: Db) -> dict[str, object]:
    product = _product(session, context, product_id)
    variants = _variants(session, product.id)
    primary = session.scalar(select(ProductSource).where(ProductSource.product_id == product.id, ProductSource.is_primary.is_(True)))
    mapping = session.scalar(select(PlatformMapping).where(
        PlatformMapping.product_id == product.id,
        PlatformMapping.platform == payload.platform.upper(),
    ))
    quotes = list(session.scalars(select(PricingQuote).where(PricingQuote.variant_id.in_([v.id for v in variants]), PricingQuote.platform == payload.platform.upper()))) if variants else []
    blockers: list[str] = []
    if primary is None:
        blockers.append("PRIMARY_SOURCE_REQUIRED")
    if mapping is None:
        blockers.append("PLATFORM_MAPPING_REQUIRED")
    if len(quotes) < len(variants):
        blockers.append("PRICING_QUOTE_REQUIRED")
    if not payload.title.strip():
        blockers.append("TITLE_REQUIRED")
    if not payload.description.strip():
        blockers.append("DESCRIPTION_REQUIRED")
    if not payload.image_urls:
        blockers.append("IMAGE_REQUIRED")
    dependency = {
        "product_id": str(product.id), "row_version": product.row_version,
        "source_id": str(primary.id) if primary else None,
        "mapping_id": str(mapping.id) if mapping else None,
        "pricing_quote_ids": sorted(str(q.id) for q in quotes),
    }
    package_payload: dict[str, object] = {
        "product_code": product.product_code, "platform": payload.platform.upper(),
        "title": payload.title, "description": payload.description,
        "bullet_points": payload.bullet_points, "image_urls": payload.image_urls,
        "variants": [{"sku_code": v.sku_code, "option_values": v.option_values_json} for v in variants],
        "pricing": [{"variant_id": str(q.variant_id), "price": str(q.recommended_price), "currency": q.currency} for q in quotes],
        "category_id": mapping.category_id if mapping else None,
        "type_id": mapping.type_id if mapping else None,
        "attributes": mapping.attributes_json if mapping else {},
    }
    canonical = json.dumps({"payload": package_payload, "dependency": dependency}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(canonical).hexdigest()
    item = ListingReadyPackage(
        organization_id=context.organization_id, business_space_id=context.business_space_id,
        product_id=product.id, platform=payload.platform.upper(),
        status="READY" if not blockers else "BLOCKED", payload_json=package_payload,
        validation_json={"blockers": blockers}, dependency_snapshot_json=dependency,
        digest=digest, created_by_account_id=context.account_id,
    )
    session.add(item)
    _revision(session, context, product, "LISTING_PACKAGE_CREATED", {"platform": item.platform, "digest": digest, "status": item.status})
    session.flush()
    return {"id": str(item.id), "product_id": str(product.id), "platform": item.platform, "status": item.status, "payload": item.payload_json, "validation": item.validation_json, "dependency_snapshot": item.dependency_snapshot_json, "digest": item.digest, "external_write": False}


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
    if item.status != "READY":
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
