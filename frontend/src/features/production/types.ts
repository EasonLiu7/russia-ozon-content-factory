export type ProductionSelectionStatus =
  | "PENDING"
  | "SELECTED"
  | "NOT_SELECTED"
  | "INSUFFICIENT_DATA";

export type DimensionEvidenceStatus =
  | "CURRENT"
  | "NOT_REQUIRED"
  | "REVALIDATION_REQUIRED";

export type ImageQuantityKey =
  | "main"
  | "scene"
  | "benefit"
  | "dimension"
  | "usage"
  | "package"
  | "comparison";

export type ImageQuantities = Record<ImageQuantityKey, number>;

export interface ProductionDraft {
  selectionStatus: ProductionSelectionStatus;
  quantities: ImageQuantities;
  insufficientReason: string | null;
}

export interface SkuAttribute {
  name_zh: string;
  value_zh: string;
}

export interface ProductSku {
  sku_id: string;
  supplier_sku_id: string | null;
  supplier_sku_name_zh: string | null;
  attributes: readonly SkuAttribute[];
  lifecycle_status: string;
  identity_needs_review: boolean;
  has_confirmed_snapshot: boolean;
  version: number;
  selection_status: ProductionSelectionStatus;
  quantities: ImageQuantities;
  insufficient_reason: string | null;
  requires_revalidation: boolean;
  blockers: readonly string[];
  dimension_evidence_status: DimensionEvidenceStatus;
}

export interface ProductSkuListResponse {
  product_id: string;
  skus: readonly ProductSku[];
}

export interface ProductionSubmissionItem {
  skuId: string;
  expectedVersion: number;
  draft: ProductionDraft;
}

export interface ProductionConfigResponse {
  version: number;
  selection_status: ProductionSelectionStatus;
  quantities: ImageQuantities;
  insufficient_reason: string | null;
  requires_revalidation: boolean;
  blockers: readonly string[];
  dimension_evidence_status: DimensionEvidenceStatus;
  quantities_cleared: boolean;
}

export interface BatchProductionItemResponse {
  sku_id: string;
  status: "SUCCEEDED" | "FAILED";
  result: ProductionConfigResponse | null;
  error_code: string | null;
  current_version: number | null;
}

export interface BatchProductionResponse {
  items: readonly BatchProductionItemResponse[];
}
