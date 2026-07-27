from dataclasses import dataclass
from enum import StrEnum


class CatalogErrorCode(StrEnum):
    CONTRACT_INVALID = "CATALOG_CONTRACT_INVALID"
    ACCOUNT_SCOPE_MISMATCH = "CATALOG_ACCOUNT_SCOPE_MISMATCH"
    UPLOAD_NOT_CONFIRMED = "CATALOG_UPLOAD_NOT_CONFIRMED"
    SEMANTIC_DIGEST_CONFLICT = "CATALOG_SEMANTIC_DIGEST_CONFLICT"
    SKU_IDENTITY_REVIEW_REQUIRED = "CATALOG_SKU_IDENTITY_REVIEW_REQUIRED"
    SNAPSHOT_IMMUTABLE = "CATALOG_SNAPSHOT_IMMUTABLE"
    VERSION_CONFLICT = "CATALOG_VERSION_CONFLICT"


class SnapshotStatus(StrEnum):
    DRAFT = "DRAFT"
    CONFIRMED = "CONFIRMED"


class CaptureOutcome(StrEnum):
    PENDING = "PENDING"
    CREATED_SNAPSHOT = "CREATED_SNAPSHOT"
    REUSED_SNAPSHOT = "REUSED_SNAPSHOT"
    FAILED = "FAILED"


class AssetKind(StrEnum):
    PRODUCT_IMAGE = "product_image"
    DETAIL_IMAGE = "detail_image"
    INSTRUCTION_IMAGE = "instruction_image"
    SKU_IMAGE = "sku_image"
    PACKAGE_IMAGE = "package_image"


class SkuIdentityKind(StrEnum):
    SUPPLIER_ID = "SUPPLIER_ID"
    ATTRIBUTE_DIGEST = "ATTRIBUTE_DIGEST"
    MANUAL_CANONICAL = "MANUAL_CANONICAL"


class SkuLifecycleStatus(StrEnum):
    ACTIVE = "ACTIVE"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    MISSING_LATEST = "MISSING_LATEST"
    RETIRED_CONFIRMED = "RETIRED_CONFIRMED"


class MappingSource(StrEnum):
    MANIFEST_EXPLICIT = "MANIFEST_EXPLICIT"
    INFERRED_CANDIDATE = "INFERRED_CANDIDATE"


class CandidateStatus(StrEnum):
    PENDING = "PENDING"
    CONFIRMED_SAME = "CONFIRMED_SAME"
    CONFIRMED_DIFFERENT = "CONFIRMED_DIFFERENT"


class CorrectionDecisionType(StrEnum):
    ASSET_INCLUDE = "ASSET_INCLUDE"
    ASSET_EXCLUDE = "ASSET_EXCLUDE"
    ASSET_RECLASSIFY = "ASSET_RECLASSIFY"
    SKU_MAPPING_CONFIRM = "SKU_MAPPING_CONFIRM"
    SKU_MAPPING_REJECT = "SKU_MAPPING_REJECT"
    SKU_STATUS_CHANGE = "SKU_STATUS_CHANGE"
    CORRECTION_REVOKE = "CORRECTION_REVOKE"


@dataclass(frozen=True, slots=True)
class CanonicalManifest:
    persisted: dict[str, object]
    semantic_projection: dict[str, object]
    semantic_digest: str
    legacy_semantic_digest: str
    has_ambiguous_asset_content_identity: bool
