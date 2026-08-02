from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.accounts.router import ApiError
from app.modules.catalog.models import Asset, CaptureSnapshot, SnapshotSku, SourceProduct
from app.modules.catalog.types import SnapshotStatus
from app.modules.merchandising.models import (
    MasterProduct,
    MasterVariant,
    ProductRevision,
    ProductSource,
)
from app.modules.selection.models import (
    CandidateProduct,
    SelectionProject,
    SelectionResult,
    SelectionRun,
)
from app.modules.selection.schemas import (
    SelectionProjectCreate,
    SelectionProjectUpdate,
    SelectionResultClaim,
)
from app.modules.tenancy.service import TenantContext


SOURCE_KIND = "1688_CAPTURE_SNAPSHOT"
SOURCE_DATASET = "CONFIRMED_1688_CAPTURE_SNAPSHOTS"
RESULT_RETENTION = timedelta(days=7)
SUPPORTED_PRESETS = frozenset({"DATA_COMPLETENESS"})
SUPPORTED_CONDITIONS = frozenset(
    {
        "source_platform",
        "confirmed_only",
        "category",
        "keyword",
        "minimum_price",
        "maximum_price",
        "min_purchase_price",
        "max_purchase_price",
    }
)
SUPPORTED_GATES = frozenset({"minimum_score", "enabled"})


def _utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def project_view(project: SelectionProject) -> dict[str, object]:
    return {
        "id": str(project.id),
        "name": project.name,
        "target_market": project.target_market,
        "target_platform": project.target_platform,
        "presets": project.presets_json,
        "conditions": project.conditions_json,
        "gates": project.gates_json,
        "row_version": project.row_version,
        "status": project.status,
        "created_at": _utc_iso(project.created_at),
        "updated_at": _utc_iso(project.updated_at),
        "external_write": False,
    }


def run_view(run: SelectionRun) -> dict[str, object]:
    return {
        "id": str(run.id),
        "project_id": str(run.project_id),
        "project_version": run.project_version,
        "status": run.status,
        "coverage": run.coverage_json,
        "total_count": run.total_count,
        "recommended_count": run.recommended_count,
        "watch_count": run.watch_count,
        "eliminated_count": run.eliminated_count,
        "row_version": run.row_version,
        "created_at": _utc_iso(run.created_at),
        "completed_at": _utc_iso(run.completed_at),
        "external_write": False,
    }


def result_view(result: SelectionResult) -> dict[str, object]:
    return {
        "id": str(result.id),
        "run_id": str(result.run_id),
        "source_kind": result.source_kind,
        "source_product_id": str(result.source_product_id),
        "snapshot_id": str(result.snapshot_id),
        "title": result.title,
        "thumbnail_url": result.thumbnail_url,
        "supplier_name": result.supplier_name,
        "purchase_price": (
            format(result.purchase_price, ".2f")
            if result.purchase_price is not None
            else None
        ),
        "score": float(result.score),
        "classification": result.classification,
        "evidence": result.evidence_json,
        "retention_until": _utc_iso(result.retention_until),
        "candidate_id": str(result.candidate_id),
        "claimed_master_product_id": (
            str(result.claimed_master_product_id)
            if result.claimed_master_product_id is not None
            else None
        ),
        "row_version": result.row_version,
        "external_write": False,
    }


def master_product_view(product: MasterProduct) -> dict[str, object]:
    return {
        "id": str(product.id),
        "product_code": product.product_code,
        "name": product.name,
        "status": product.status,
        "row_version": product.row_version,
    }


def _manifest_text(manifest: dict[str, object], *keys: str) -> str | None:
    for key in keys:
        value = manifest.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _url_from_value(value: object) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith(("https://", "http://")):
            return stripped
        return None
    if isinstance(value, list):
        for item in value:
            found = _url_from_value(item)
            if found is not None:
                return found
    if isinstance(value, dict):
        for key in ("url", "src", "source_url", "image_url"):
            found = _url_from_value(value.get(key))
            if found is not None:
                return found
    return None


def _manifest_thumbnail(manifest: dict[str, object]) -> str | None:
    for key in (
        "thumbnail_url",
        "main_image_url",
        "main_image",
        "product_images",
        "images",
    ):
        found = _url_from_value(manifest.get(key))
        if found is not None:
            return found
    return None


def _snapshot_skus(session: Session, snapshot_id: UUID) -> list[SnapshotSku]:
    return list(
        session.scalars(
            select(SnapshotSku)
            .where(SnapshotSku.snapshot_id == snapshot_id)
            .order_by(SnapshotSku.supplier_sku_id_observed, SnapshotSku.id)
        )
    )


def _sku_evidence(values: list[SnapshotSku]) -> list[dict[str, object]]:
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


def _internal_sku_code(product_code: str, sku: SnapshotSku) -> str:
    """Build a stable, product-scoped code instead of trusting supplier SKU identity."""
    identity = ":".join(
        (
            str(sku.sku_id),
            sku.supplier_sku_id_observed or "",
            sku.attributes_digest,
        )
    )
    suffix = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12]
    return f"{product_code[:80]}-{suffix}"


def _decimal_condition(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (ValueError, ArithmeticError):
        return None


def _matches_conditions(
    *,
    conditions: dict[str, object],
    source: SourceProduct,
    snapshot: CaptureSnapshot,
    title: str,
    price: Decimal | None,
) -> bool:
    source_platform = conditions.get("source_platform")
    if isinstance(source_platform, str) and source_platform.strip():
        if source.source_platform.casefold() != source_platform.strip().casefold():
            return False

    keyword_value = conditions.get("category") or conditions.get("keyword")
    if isinstance(keyword_value, str) and keyword_value.strip():
        searchable: list[str] = [title]
        for key in ("category", "category_name", "category_path", "keywords"):
            value = snapshot.manifest_json.get(key)
            if isinstance(value, str):
                searchable.append(value)
            elif isinstance(value, list):
                searchable.extend(str(item) for item in value)
        haystack = " ".join(searchable).casefold()
        if keyword_value.strip().casefold() not in haystack:
            return False

    minimum = _decimal_condition(
        conditions.get("minimum_price", conditions.get("min_purchase_price"))
    )
    maximum = _decimal_condition(
        conditions.get("maximum_price", conditions.get("max_purchase_price"))
    )
    if minimum is not None and (price is None or price < minimum):
        return False
    if maximum is not None and (price is None or price > maximum):
        return False
    return True


def _unsupported_configuration(project: SelectionProject) -> list[str]:
    blockers: list[str] = []
    unsupported_presets = sorted(
        preset for preset in project.presets_json if preset not in SUPPORTED_PRESETS
    )
    if unsupported_presets:
        blockers.append(f"UNSUPPORTED_PRESETS:{','.join(unsupported_presets)}")
    unsupported_conditions = sorted(
        key for key in project.conditions_json if key not in SUPPORTED_CONDITIONS
    )
    if unsupported_conditions:
        blockers.append(
            f"UNSUPPORTED_CONDITIONS:{','.join(unsupported_conditions)}"
        )
    unsupported_gates = sorted(
        key for key in project.gates_json if key not in SUPPORTED_GATES
    )
    if unsupported_gates:
        blockers.append(f"UNSUPPORTED_GATES:{','.join(unsupported_gates)}")
    enabled_gates = project.gates_json.get("enabled")
    if isinstance(enabled_gates, list) and enabled_gates:
        blockers.append(
            "UNAVAILABLE_REAL_GATE_DATA:"
            + ",".join(sorted(str(value) for value in enabled_gates))
        )
    return blockers


class SelectionService:
    def __init__(
        self, *, session: Session, context: TenantContext
    ) -> None:
        self._session = session
        self._context = context

    def _project(self, project_id: UUID) -> SelectionProject:
        project = self._session.scalar(
            select(SelectionProject).where(
                SelectionProject.id == project_id,
                SelectionProject.organization_id == self._context.organization_id,
                SelectionProject.business_space_id == self._context.business_space_id,
            )
        )
        if project is None:
            raise ApiError(
                status_code=404,
                code="SELECTION_PROJECT_NOT_FOUND",
                message="选品项目不存在",
            )
        return project

    def _run(self, run_id: UUID) -> SelectionRun:
        run = self._session.scalar(
            select(SelectionRun).where(
                SelectionRun.id == run_id,
                SelectionRun.organization_id == self._context.organization_id,
                SelectionRun.business_space_id == self._context.business_space_id,
            )
        )
        if run is None:
            raise ApiError(
                status_code=404,
                code="SELECTION_RUN_NOT_FOUND",
                message="选品运行不存在",
            )
        return run

    def _result(self, result_id: UUID) -> SelectionResult:
        result = self._session.scalar(
            select(SelectionResult).where(
                SelectionResult.id == result_id,
                SelectionResult.organization_id == self._context.organization_id,
                SelectionResult.business_space_id == self._context.business_space_id,
            ).with_for_update()
        )
        if result is None:
            raise ApiError(
                status_code=404,
                code="SELECTION_RESULT_NOT_FOUND",
                message="选品结果不存在",
            )
        retention_until = result.retention_until
        if retention_until.tzinfo is None:
            retention_until = retention_until.replace(tzinfo=UTC)
        if (
            result.claimed_master_product_id is None
            and retention_until <= datetime.now(UTC)
        ):
            raise ApiError(
                status_code=410,
                code="SELECTION_RESULT_EXPIRED",
                message="未保存的选品结果已超过七天保留期",
            )
        return result

    def _claimed_product(self, product_id: UUID) -> MasterProduct:
        product = self._session.scalar(
            select(MasterProduct).where(
                MasterProduct.id == product_id,
                MasterProduct.organization_id == self._context.organization_id,
                MasterProduct.business_space_id == self._context.business_space_id,
            )
        )
        if product is None:
            raise ApiError(
                status_code=409,
                code="CLAIMED_PRODUCT_NOT_FOUND",
                message="已认领的标准商品不存在或不属于当前业务空间",
            )
        return product

    def create_project(self, payload: SelectionProjectCreate) -> SelectionProject:
        project = SelectionProject(
            organization_id=self._context.organization_id,
            business_space_id=self._context.business_space_id,
            name=payload.name,
            target_market=payload.target_market.upper(),
            target_platform=payload.target_platform.upper(),
            presets_json=payload.presets,
            conditions_json=payload.conditions,
            gates_json=payload.gates,
            created_by_account_id=self._context.account_id,
        )
        self._session.add(project)
        self._session.flush()
        return project

    def list_projects(self) -> list[SelectionProject]:
        return list(
            self._session.scalars(
                select(SelectionProject)
                .where(
                    SelectionProject.organization_id == self._context.organization_id,
                    SelectionProject.business_space_id == self._context.business_space_id,
                )
                .order_by(SelectionProject.updated_at.desc(), SelectionProject.id)
            )
        )

    def update_project(
        self, project_id: UUID, payload: SelectionProjectUpdate
    ) -> SelectionProject:
        updates = payload.model_dump(
            exclude={"expected_row_version"}, exclude_none=True
        )
        field_map = {
            "presets": "presets_json",
            "conditions": "conditions_json",
            "gates": "gates_json",
        }
        mapped_updates: dict[str, object] = {}
        for field, value in updates.items():
            if field in {"target_market", "target_platform"} and isinstance(value, str):
                value = value.upper()
            mapped_updates[field_map.get(field, field)] = value
        mapped_updates["row_version"] = SelectionProject.row_version + 1
        mapped_updates["updated_at"] = datetime.now(UTC)
        updated_id = self._session.scalar(
            update(SelectionProject)
            .where(
                SelectionProject.id == project_id,
                SelectionProject.organization_id == self._context.organization_id,
                SelectionProject.business_space_id == self._context.business_space_id,
                SelectionProject.row_version == payload.expected_row_version,
            )
            .values(**mapped_updates)
            .returning(SelectionProject.id)
        )
        if updated_id is None:
            self._project(project_id)
            raise ApiError(
                status_code=409,
                code="ROW_VERSION_CONFLICT",
                message="选品项目已被其他成员更新",
            )
        return self._project(updated_id)

    def _confirmed_sources(self) -> list[tuple[SourceProduct, CaptureSnapshot]]:
        rows = self._session.execute(
            select(SourceProduct, CaptureSnapshot)
            .join(
                CaptureSnapshot,
                CaptureSnapshot.source_product_id == SourceProduct.id,
            )
            .where(
                SourceProduct.organization_id == self._context.organization_id,
                SourceProduct.account_id == self._context.account_id,
                SourceProduct.source_platform == "1688",
                CaptureSnapshot.account_id == self._context.account_id,
                CaptureSnapshot.organization_id == self._context.organization_id,
                CaptureSnapshot.status == SnapshotStatus.CONFIRMED,
            )
            .order_by(
                SourceProduct.id,
                CaptureSnapshot.confirmed_at.desc(),
                CaptureSnapshot.created_at.desc(),
            )
        ).all()
        latest: list[tuple[SourceProduct, CaptureSnapshot]] = []
        observed_source_ids: set[UUID] = set()
        for source, snapshot in rows:
            if source.id in observed_source_ids:
                continue
            observed_source_ids.add(source.id)
            latest.append((source, snapshot))
        return latest

    def _candidate(
        self,
        *,
        source: SourceProduct,
        snapshot: CaptureSnapshot,
        evidence: dict[str, object],
    ) -> CandidateProduct:
        candidate = self._session.scalar(
            select(CandidateProduct).where(
                CandidateProduct.organization_id == self._context.organization_id,
                CandidateProduct.business_space_id == self._context.business_space_id,
                CandidateProduct.source_kind == SOURCE_KIND,
                CandidateProduct.source_product_id == source.id,
            )
        )
        if candidate is None:
            try:
                with self._session.begin_nested():
                    candidate = CandidateProduct(
                        organization_id=self._context.organization_id,
                        business_space_id=self._context.business_space_id,
                        source_kind=SOURCE_KIND,
                        source_product_id=source.id,
                        snapshot_id=snapshot.id,
                        canonical_key=f"1688:{source.supplier_product_id}",
                        evidence_json=evidence,
                        created_by_account_id=self._context.account_id,
                    )
                    self._session.add(candidate)
                    self._session.flush([candidate])
            except IntegrityError:
                candidate = self._session.scalar(
                    select(CandidateProduct).where(
                        CandidateProduct.organization_id
                        == self._context.organization_id,
                        CandidateProduct.business_space_id
                        == self._context.business_space_id,
                        CandidateProduct.source_kind == SOURCE_KIND,
                        CandidateProduct.source_product_id == source.id,
                    )
                )
                if candidate is None:
                    raise ApiError(
                        status_code=409,
                        code="CANDIDATE_CONCURRENT_CREATE_CONFLICT",
                        message="候选商品正在由其他运行创建，请重试",
                    )
            return candidate
        if candidate.snapshot_id != snapshot.id:
            candidate.snapshot_id = snapshot.id
            candidate.evidence_json = evidence
            candidate.row_version += 1
            candidate.updated_at = datetime.now(UTC)
        return candidate

    def create_run(self, project_id: UUID) -> SelectionRun:
        project = self._project(project_id)
        if project.status != "ACTIVE":
            raise ApiError(
                status_code=409,
                code="SELECTION_PROJECT_NOT_ACTIVE",
                message="已归档的选品项目不能运行",
            )
        run = SelectionRun(
            organization_id=self._context.organization_id,
            business_space_id=self._context.business_space_id,
            project_id=project.id,
            project_version=project.row_version,
            status="RUNNING",
            project_snapshot_json={
                "name": project.name,
                "target_market": project.target_market,
                "target_platform": project.target_platform,
                "presets": project.presets_json,
                "conditions": project.conditions_json,
                "gates": project.gates_json,
            },
            coverage_json={
                "datasets": [SOURCE_DATASET],
                "notes": [
                    "仅使用当前组织当前账号已持久化且已确认的 1688 商品快照；"
                    "不伪造平台全量数据、销量、竞争度或样例商品。"
                ],
                "scanned_count": 0,
                "matched_count": 0,
                "excluded_count": 0,
            },
            created_by_account_id=self._context.account_id,
        )
        self._session.add(run)
        self._session.flush()

        configuration_blockers = _unsupported_configuration(project)
        if configuration_blockers:
            coverage = dict(run.coverage_json)
            raw_notes = coverage.get("notes")
            notes = (
                [str(note) for note in raw_notes]
                if isinstance(raw_notes, list)
                else []
            )
            notes.append(
                "已保存的预设、条件或门禁缺少真实数据支撑；本次返回空结果池，"
                "不会忽略配置后伪装成推荐商品。"
            )
            coverage["notes"] = notes
            coverage["blocked_reasons"] = configuration_blockers
            run.coverage_json = coverage
            run.status = "COMPLETED"
            run.completed_at = datetime.now(UTC)
            self._session.flush()
            return run

        recommended_threshold = 70.0
        raw_threshold = project.gates_json.get("minimum_score")
        if isinstance(raw_threshold, (int, float)) and not isinstance(raw_threshold, bool):
            recommended_threshold = min(100.0, max(0.0, float(raw_threshold)))
        watch_threshold = max(40.0, recommended_threshold - 30.0)
        counts = {"RECOMMENDED": 0, "WATCH": 0, "ELIMINATED": 0}
        scanned_count = 0
        excluded_count = 0

        for source, snapshot in self._confirmed_sources():
            scanned_count += 1
            skus = _snapshot_skus(self._session, snapshot.id)
            prices = [sku.price_cny for sku in skus if sku.price_cny is not None]
            manifest_title = _manifest_text(
                snapshot.manifest_json, "title", "title_zh", "subject"
            )
            title = manifest_title or f"1688 商品 {source.supplier_product_id}"
            thumbnail = _manifest_thumbnail(snapshot.manifest_json)
            if thumbnail is None:
                thumbnail = self._session.scalar(
                    select(Asset.source_url_canonical)
                    .where(
                        Asset.snapshot_id == snapshot.id,
                        Asset.source_url_canonical.is_not(None),
                    )
                    .order_by(Asset.kind, Asset.created_at, Asset.id)
                    .limit(1)
                )
            supplier_name = _manifest_text(
                snapshot.manifest_json,
                "supplier_name",
                "company_name",
                "supplier",
            )
            price = min(prices) if prices else None
            if not _matches_conditions(
                conditions=project.conditions_json,
                source=source,
                snapshot=snapshot,
                title=title,
                price=price,
            ):
                excluded_count += 1
                continue
            score = Decimal("0")
            if manifest_title:
                score += Decimal("35")
            if skus:
                score += Decimal("30")
            if price is not None:
                score += Decimal("20")
            if thumbnail is not None:
                score += Decimal("15")
            numeric_score = float(score)
            if numeric_score >= recommended_threshold:
                classification = "RECOMMENDED"
            elif numeric_score >= watch_threshold:
                classification = "WATCH"
            else:
                classification = "ELIMINATED"
            evidence: dict[str, object] = {
                "score_basis": "CONFIRMED_SOURCE_DATA_COMPLETENESS_V1",
                "has_title": bool(manifest_title),
                "has_skus": bool(skus),
                "has_purchase_price": price is not None,
                "has_thumbnail": thumbnail is not None,
                "sku_count": len(skus),
                "semantic_digest": snapshot.semantic_digest,
                "confirmed_at": _utc_iso(snapshot.confirmed_at),
                "market_metrics_available": False,
            }
            candidate = self._candidate(
                source=source,
                snapshot=snapshot,
                evidence=evidence,
            )
            self._session.add(
                SelectionResult(
                    organization_id=self._context.organization_id,
                    business_space_id=self._context.business_space_id,
                    run_id=run.id,
                    source_kind=SOURCE_KIND,
                    source_product_id=source.id,
                    snapshot_id=snapshot.id,
                    title=title,
                    thumbnail_url=thumbnail,
                    supplier_name=supplier_name,
                    purchase_price=price,
                    score=score,
                    classification=classification,
                    evidence_json=evidence,
                    retention_until=datetime.now(UTC) + RESULT_RETENTION,
                    candidate_id=candidate.id,
                    claimed_master_product_id=candidate.claimed_master_product_id,
                )
            )
            counts[classification] += 1

        run.total_count = sum(counts.values())
        run.recommended_count = counts["RECOMMENDED"]
        run.watch_count = counts["WATCH"]
        run.eliminated_count = counts["ELIMINATED"]
        run.status = "COMPLETED"
        run.completed_at = datetime.now(UTC)
        coverage = dict(run.coverage_json)
        coverage.update(
            {
                "scanned_count": scanned_count,
                "matched_count": run.total_count,
                "excluded_count": excluded_count,
            }
        )
        raw_notes = coverage.get("notes")
        notes = [str(note) for note in raw_notes] if isinstance(raw_notes, list) else []
        if any(preset != "DATA_COMPLETENESS" for preset in project.presets_json):
            notes.append(
                "当前只执行确认快照条件筛选与来源数据完整度评分；其他已保存预设会在对应真实指标接入后启用。"
            )
        enabled_gates = project.gates_json.get("enabled")
        if isinstance(enabled_gates, list) and enabled_gates:
            notes.append(
                "利润、重量与合规门禁需要相应真实字段；当前选品运行不会用缺失值推断通过。"
            )
        coverage["notes"] = notes
        run.coverage_json = coverage
        self._session.flush()
        return run

    def list_runs(self, project_id: UUID | None = None) -> list[SelectionRun]:
        statement = select(SelectionRun).where(
            SelectionRun.organization_id == self._context.organization_id,
            SelectionRun.business_space_id == self._context.business_space_id,
        )
        if project_id is not None:
            statement = statement.where(SelectionRun.project_id == project_id)
        return list(
            self._session.scalars(
                statement.order_by(SelectionRun.created_at.desc(), SelectionRun.id)
            )
        )

    def list_results(self, run_id: UUID) -> list[SelectionResult]:
        self._run(run_id)
        now = datetime.now(UTC)
        return list(
            self._session.scalars(
                select(SelectionResult)
                .where(
                    SelectionResult.run_id == run_id,
                    SelectionResult.organization_id == self._context.organization_id,
                    SelectionResult.business_space_id == self._context.business_space_id,
                    or_(
                        SelectionResult.retention_until > now,
                        SelectionResult.claimed_master_product_id.is_not(None),
                    ),
                )
                .order_by(
                    SelectionResult.classification,
                    SelectionResult.score.desc(),
                    SelectionResult.id,
                )
            )
        )

    @staticmethod
    def _claim_digest(
        result_id: UUID, payload: SelectionResultClaim
    ) -> str:
        canonical = json.dumps(
            {
                "result_id": str(result_id),
                "product_code": payload.product_code,
                "name": payload.name,
                "expected_row_version": payload.expected_row_version,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _claim_response(
        self,
        *,
        result: SelectionResult,
        product: MasterProduct,
        replayed: bool,
    ) -> dict[str, object]:
        return {
            "result": result_view(result),
            "master_product": master_product_view(product),
            "replayed": replayed,
            "external_write": False,
        }

    def _mark_claimed(
        self,
        *,
        result: SelectionResult,
        candidate: CandidateProduct,
        product: MasterProduct,
        idempotency_key: str,
        request_digest: str,
    ) -> None:
        if candidate.claimed_master_product_id is None:
            candidate.claimed_master_product_id = product.id
            candidate.status = "CLAIMED"
            candidate.row_version += 1
        if candidate.claim_idempotency_key is None:
            candidate.claim_idempotency_key = idempotency_key
            candidate.claim_request_digest = request_digest
        candidate.updated_at = datetime.now(UTC)
        if result.claimed_master_product_id is None:
            result.claimed_master_product_id = product.id
            result.row_version += 1
            result.updated_at = datetime.now(UTC)

    def _flush_claim_or_recover(
        self,
        *,
        result_id: UUID,
        idempotency_key: str,
        request_digest: str,
    ) -> dict[str, object] | None:
        try:
            self._session.flush()
            return None
        except IntegrityError:
            self._session.rollback()
        key_owner = self._session.scalar(
            select(CandidateProduct).where(
                CandidateProduct.organization_id == self._context.organization_id,
                CandidateProduct.business_space_id == self._context.business_space_id,
                CandidateProduct.claim_idempotency_key == idempotency_key,
            )
        )
        if key_owner is None:
            raise ApiError(
                status_code=409,
                code="SELECTION_CLAIM_CONFLICT",
                message="选品认领与另一事务冲突，请刷新后重试",
            )
        if key_owner.claim_request_digest != request_digest:
            raise ApiError(
                status_code=409,
                code="IDEMPOTENCY_KEY_REUSED",
                message="幂等键已用于不同的选品认领请求",
            )
        if key_owner.claimed_master_product_id is None:
            raise ApiError(
                status_code=409,
                code="IDEMPOTENCY_CLAIM_INCOMPLETE",
                message="相同幂等请求仍处于未完成状态",
            )
        current_result = self._result(result_id)
        product = self._claimed_product(key_owner.claimed_master_product_id)
        return self._claim_response(
            result=current_result, product=product, replayed=True
        )

    def claim_result(
        self,
        *,
        result_id: UUID,
        payload: SelectionResultClaim,
        idempotency_key: str | None,
    ) -> dict[str, object]:
        normalized_key = (idempotency_key or "").strip()
        if not normalized_key:
            raise ApiError(
                status_code=400,
                code="IDEMPOTENCY_KEY_REQUIRED",
                message="认领选品结果必须提供 Idempotency-Key",
            )
        if len(normalized_key) > 128:
            raise ApiError(
                status_code=400,
                code="IDEMPOTENCY_KEY_INVALID",
                message="Idempotency-Key 不能超过 128 个字符",
            )
        request_digest = self._claim_digest(result_id, payload)
        result = self._result(result_id)
        candidate = self._session.scalar(
            select(CandidateProduct).where(
                CandidateProduct.id == result.candidate_id,
                CandidateProduct.organization_id == self._context.organization_id,
                CandidateProduct.business_space_id == self._context.business_space_id,
            ).with_for_update()
        )
        if candidate is None:
            raise ApiError(
                status_code=409,
                code="CANDIDATE_RELATION_MISSING",
                message="选品结果缺少候选商品关系",
            )

        key_owner = self._session.scalar(
            select(CandidateProduct).where(
                CandidateProduct.organization_id == self._context.organization_id,
                CandidateProduct.business_space_id == self._context.business_space_id,
                CandidateProduct.claim_idempotency_key == normalized_key,
            )
        )
        if key_owner is not None:
            if key_owner.claim_request_digest != request_digest:
                raise ApiError(
                    status_code=409,
                    code="IDEMPOTENCY_KEY_REUSED",
                    message="幂等键已用于不同的选品认领请求",
                )
            if key_owner.claimed_master_product_id is None:
                raise ApiError(
                    status_code=409,
                    code="IDEMPOTENCY_CLAIM_INCOMPLETE",
                    message="相同幂等请求仍处于未完成状态",
                )
            product = self._claimed_product(key_owner.claimed_master_product_id)
            return self._claim_response(
                result=result, product=product, replayed=True
            )

        if result.row_version != payload.expected_row_version:
            raise ApiError(
                status_code=409,
                code="ROW_VERSION_CONFLICT",
                message="选品结果已被其他成员更新",
            )

        if candidate.claimed_master_product_id is not None:
            if (
                candidate.claim_idempotency_key is not None
                and candidate.claim_idempotency_key != normalized_key
            ):
                raise ApiError(
                    status_code=409,
                    code="SELECTION_RESULT_ALREADY_CLAIMED",
                    message="候选商品已通过另一幂等请求认领",
                )
            product = self._claimed_product(candidate.claimed_master_product_id)
            self._mark_claimed(
                result=result,
                candidate=candidate,
                product=product,
                idempotency_key=normalized_key,
                request_digest=request_digest,
            )
            recovered = self._flush_claim_or_recover(
                result_id=result.id,
                idempotency_key=normalized_key,
                request_digest=request_digest,
            )
            if recovered is not None:
                return recovered
            return self._claim_response(
                result=result, product=product, replayed=True
            )

        source_product = self._session.scalar(
            select(SourceProduct).where(
                SourceProduct.id == result.source_product_id,
                SourceProduct.organization_id == self._context.organization_id,
                SourceProduct.account_id == self._context.account_id,
            )
        )
        snapshot = self._session.scalar(
            select(CaptureSnapshot).where(
                CaptureSnapshot.id == result.snapshot_id,
                CaptureSnapshot.source_product_id == result.source_product_id,
                CaptureSnapshot.account_id == self._context.account_id,
                CaptureSnapshot.organization_id == self._context.organization_id,
                CaptureSnapshot.status == SnapshotStatus.CONFIRMED,
            )
        )
        if source_product is None or snapshot is None:
            raise ApiError(
                status_code=409,
                code="CONFIRMED_SOURCE_SNAPSHOT_UNAVAILABLE",
                message="候选商品引用的 1688 确认快照已不可用",
            )

        existing_source = self._session.scalar(
            select(ProductSource).where(
                ProductSource.organization_id == self._context.organization_id,
                ProductSource.business_space_id == self._context.business_space_id,
                ProductSource.source_type == "1688",
                ProductSource.external_id == source_product.supplier_product_id,
            )
        )
        if existing_source is not None:
            product = self._claimed_product(existing_source.product_id)
            self._mark_claimed(
                result=result,
                candidate=candidate,
                product=product,
                idempotency_key=normalized_key,
                request_digest=request_digest,
            )
            recovered = self._flush_claim_or_recover(
                result_id=result.id,
                idempotency_key=normalized_key,
                request_digest=request_digest,
            )
            if recovered is not None:
                return recovered
            return self._claim_response(
                result=result, product=product, replayed=True
            )

        duplicate_code = self._session.scalar(
            select(MasterProduct.id).where(
                MasterProduct.organization_id == self._context.organization_id,
                MasterProduct.business_space_id == self._context.business_space_id,
                MasterProduct.product_code == payload.product_code,
            )
        )
        if duplicate_code is not None:
            raise ApiError(
                status_code=409,
                code="PRODUCT_CODE_ALREADY_EXISTS",
                message="标准商品编码已存在",
            )
        skus = _snapshot_skus(self._session, snapshot.id)
        if not skus:
            raise ApiError(
                status_code=409,
                code="CONFIRMED_1688_SNAPSHOT_HAS_NO_SKUS",
                message="1688 确认快照没有可认领的 SKU",
            )

        product = MasterProduct(
            organization_id=self._context.organization_id,
            business_space_id=self._context.business_space_id,
            product_code=payload.product_code,
            name=payload.name,
            default_language="zh-CN",
            created_by_account_id=self._context.account_id,
        )
        self._session.add(product)
        self._session.flush()
        for sku in skus:
            self._session.add(
                MasterVariant(
                    organization_id=self._context.organization_id,
                    business_space_id=self._context.business_space_id,
                    product_id=product.id,
                    sku_code=_internal_sku_code(payload.product_code, sku),
                    option_values_json={
                        "source_sku_id": str(sku.sku_id),
                        "source_attributes": sku.attributes_json,
                    },
                )
            )
        accepted_skus = _sku_evidence(skus)
        source_images = [
            str(value)
            for value in self._session.scalars(
                select(Asset.source_url_canonical)
                .where(
                    Asset.snapshot_id == snapshot.id,
                    Asset.source_url_canonical.is_not(None),
                )
                .order_by(Asset.kind, Asset.created_at, Asset.id)
            )
            if value
        ]
        if not source_images and result.thumbnail_url:
            source_images = [result.thumbnail_url]
        specifications: dict[str, object] = {}
        for sku in skus:
            for attribute in sku.attributes_json:
                if not isinstance(attribute, dict):
                    continue
                name = attribute.get("name")
                value = attribute.get("value")
                if name and value is not None:
                    specifications.setdefault(str(name), value)
        source = ProductSource(
            organization_id=self._context.organization_id,
            business_space_id=self._context.business_space_id,
            product_id=product.id,
            source_type="1688",
            external_id=source_product.supplier_product_id,
            url=source_product.canonical_product_url,
            supplier_name=result.supplier_name,
            is_primary=True,
            purchase_price=result.purchase_price,
            currency="CNY",
            source_snapshot_json={
                "priority": 1,
                "source_product_id": str(source_product.id),
                "accepted_snapshot_id": str(snapshot.id),
                "current_snapshot_id": str(snapshot.id),
                "semantic_digest": snapshot.semantic_digest,
                "accepted_skus": accepted_skus,
                "current_skus": accepted_skus,
                "differences": [],
            },
            business_data_json={
                "title": result.title,
                "priority": 1,
                "images": source_images,
                "specifications": specifications,
                "accepted_skus": accepted_skus,
                "selection_result_id": str(result.id),
                "selection_evidence": result.evidence_json,
            },
        )
        self._session.add(source)
        self._session.add(
            ProductRevision(
                organization_id=self._context.organization_id,
                business_space_id=self._context.business_space_id,
                product_id=product.id,
                revision_type="SELECTION_RESULT_CLAIMED",
                snapshot_json={
                    "selection_result_id": str(result.id),
                    "candidate_id": str(candidate.id),
                    "source_product_id": str(source_product.id),
                    "snapshot_id": str(snapshot.id),
                    "semantic_digest": snapshot.semantic_digest,
                    "variant_count": len(skus),
                },
                actor_account_id=self._context.account_id,
            )
        )
        self._mark_claimed(
            result=result,
            candidate=candidate,
            product=product,
            idempotency_key=normalized_key,
            request_digest=request_digest,
        )
        recovered = self._flush_claim_or_recover(
            result_id=result.id,
            idempotency_key=normalized_key,
            request_digest=request_digest,
        )
        if recovered is not None:
            return recovered
        return self._claim_response(result=result, product=product, replayed=False)
