import { apiClient } from "@/shared/api/client";

export type MasterVariant = {
  id: string;
  sku_code: string;
  option_values: Record<string, unknown>;
  barcode: string | null;
  status: string;
};

export type ProductSource = {
  id: string;
  source_type: string;
  external_id: string;
  url: string | null;
  supplier_name: string | null;
  is_primary: boolean;
  purchase_price: string | null;
  currency: string;
  source_snapshot: Record<string, unknown>;
  priority: number;
};

export type MasterProduct = {
  id: string;
  product_code: string;
  name: string;
  brand: string | null;
  default_language: string;
  status: string;
  row_version: number;
  catalog_product_id?: string | null;
  variants: MasterVariant[];
  sources: ProductSource[];
  platform_mappings: Array<{
    platform: string;
    category_id: string;
    type_id: string | null;
    attributes: {
      values?: Record<string, unknown>;
      required_attribute_ids?: string[];
      contract?: Array<Record<string, unknown>>;
      real_validation?: Record<string, unknown> | null;
    };
    packaging: Record<string, unknown>;
    compliance: Record<string, unknown>;
    rule_version: string;
    updated_at: string;
  }>;
  pricing_quotes: Array<{
    id: string;
    variant_id: string;
    platform: string;
    currency: string;
    recommended_price: string;
    calculation: Record<string, unknown>;
    gate: { passed?: boolean; blockers?: string[] };
    created_at: string;
  }>;
  revisions: Array<{ id: string; revision_type: string; snapshot: Record<string, unknown> }>;
  readiness: {
    has_primary_source: boolean;
    mapped_platforms: string[];
    listing_ready: boolean;
  };
  production_summary: {
    identity: {
      thumbnail_url: string | null;
      image_state: "AVAILABLE" | "MISSING";
      source_title: string;
      source_platform: string | null;
      supplier_name: string | null;
      variant_summary: string;
    };
    stage: "SOURCE" | "MAPPING" | "CONTENT" | "PRICING" | "REVIEW" | "DRY_RUN";
    stage_label: string;
    blockers: string[];
    next_action: { code: string; label: string };
    metrics: {
      sku_count: number;
      source_count: number;
      backup_source_count: number;
      attribute_completion: number;
      latest_margin_rate: string | null;
    };
    assignee: string | null;
  };
};

export type ListingPackage = {
  id: string;
  product_id: string;
  platform: string;
  status: string;
  validation: Record<string, unknown>;
  payload: Record<string, unknown>;
  dependency_snapshot: Record<string, unknown>;
  digest: string;
  frozen_at: string | null;
  created_at: string;
  external_write: false;
};

export const listMasterProducts = (signal?: AbortSignal) =>
  apiClient.request<{ items: MasterProduct[]; total: number }>(
    "/api/v1/merchandising/products",
    { signal },
  );

export type IntakeCandidate = {
  source_product_id: string;
  snapshot_id: string;
  supplier_product_id: string;
  url: string;
  title: string;
  sku_count: number;
  confirmed_at: string | null;
  claimed: boolean;
};

export const listIntakeCandidates = (signal?: AbortSignal) =>
  apiClient.request<{ items: IntakeCandidate[]; total: number }>(
    "/api/v1/merchandising/products/intake-candidates",
    { signal },
  );

export type OzonCategoryCandidate = {
  category_id: string;
  category_name: string;
  type_id: string;
  type_name: string;
  path: string[];
};

export const searchOzonCategories = (query: string, signal?: AbortSignal) =>
  apiClient.request<{
    items: OzonCategoryCandidate[];
    total: number;
    external_write: false;
  }>(`/api/v1/merchandising/ozon/categories?query=${encodeURIComponent(query)}`, {
    signal,
  });

export const claim1688Product = (payload: {
  source_product_id: string;
  snapshot_id: string;
  product_code: string;
  name: string;
  brand?: string;
}) =>
  apiClient.request<MasterProduct>("/api/v1/merchandising/products/claim-1688", {
    method: "POST",
    json: payload,
  });

export const createSelfOwnedBatch = (products: Array<{
  product_code: string;
  name: string;
  purchase_price: string;
  weight_g: string;
  supplier_name?: string;
  variants: Array<{ sku_code: string; option_values: Record<string, string> }>;
}>) =>
  apiClient.request<{ items: MasterProduct[]; total: number }>(
    "/api/v1/merchandising/products/self-owned/batch",
    { method: "POST", json: { products } },
  );

export const mapOzonProduct = (
  productId: string,
  payload: {
    category_id: string;
    type_id: string;
    attributes: Record<string, unknown>;
    required_attribute_ids: string[];
    validate_with_ozon: boolean;
    store_reference?: string;
  },
) =>
  apiClient.request<{
    readiness: {
      ready: boolean;
      blockers: string[];
      missing_required_attribute_ids: string[];
    };
  }>(`/api/v1/merchandising/products/${productId}/platform-mappings/OZON`, {
    method: "PUT",
    json: payload,
  });

export const addProductSource = (
  productId: string,
  payload: {
    source_type: string;
    external_id: string;
    url?: string;
    supplier_name?: string;
    is_primary: boolean;
    purchase_price?: string;
    currency: string;
    priority: number;
    source_snapshot: Record<string, unknown>;
  },
) =>
  apiClient.request<ProductSource>(
    `/api/v1/merchandising/products/${productId}/sources`,
    { method: "POST", json: payload },
  );

export const refresh1688Source = (
  productId: string,
  sourceId: string,
  snapshotId: string,
) =>
  apiClient.request<{
    source: ProductSource;
    differences: Array<Record<string, unknown>>;
    master_overwritten: false;
  }>(
    `/api/v1/merchandising/products/${productId}/sources/${sourceId}/refresh`,
    { method: "POST", json: { snapshot_id: snapshotId } },
  );

export const createPricingQuote = (
  variantId: string,
  payload: {
    platform: string;
    currency: string;
    exchange_rate: string;
    platform_fee_rate: string;
    logistics_cost: string;
    target_margin_rate: string;
    sale_price?: string;
    weight_g: string;
    domestic_shipping_cost: string;
    packaging_cost: string;
    other_cost: string;
    minimum_margin_rate: string;
  },
) =>
  apiClient.request<{
    recommended_price: string;
    calculation: Record<string, unknown>;
    gate: { passed: boolean; blockers: string[] };
  }>(`/api/v1/merchandising/variants/${variantId}/pricing-quotes`, {
    method: "POST",
    json: payload,
  });

export const createListingPackage = (
  productId: string,
  payload: {
    platform: string;
    title: string;
    description: string;
    bullet_points: string[];
    image_urls: string[];
    content_provider: string;
    content_failure_code?: string;
    image_failure_code?: string;
    content_package_id?: string;
    image_package_ids?: string[];
  },
) =>
  apiClient.request<ListingPackage & { payload: Record<string, unknown> }>(
    `/api/v1/merchandising/products/${productId}/listing-packages`,
    { method: "POST", json: payload },
  );

export const listListingPackages = (signal?: AbortSignal) =>
  apiClient.request<{ items: ListingPackage[]; total: number }>(
    "/api/v1/merchandising/listing-packages",
    { signal },
  );

export const reviewListingPackage = (
  packageId: string,
  decision: "APPROVE" | "REJECT",
  reason = "",
) =>
  apiClient.request<ListingPackage>(
    `/api/v1/merchandising/listing-packages/${packageId}/review`,
    { method: "POST", json: { decision, reason } },
  );

export const freezeListingPackage = (packageId: string) =>
  apiClient.request<ListingPackage>(
    `/api/v1/merchandising/listing-packages/${packageId}/freeze`,
    { method: "POST" },
  );

export const runListingDryRun = (packageId: string, storeReference: string) =>
  apiClient.request<{
    mode: "DRY_RUN";
    status: "READY" | "BLOCKED";
    field_results: Array<{
      field: string;
      passed: boolean;
      code: string;
      severity: string;
    }>;
    external_write: false;
    write_endpoint_calls: 0;
  }>(`/api/v1/merchandising/listing-packages/${packageId}/ozon-dry-run`, {
    method: "POST",
    json: { store_reference: storeReference },
  });

export type ProductionJobAction =
  | "ASSIGN_OWNER"
  | "RECOMMEND_CATEGORY"
  | "GENERATE_CONTENT"
  | "RUN_PRICING"
  | "SUBMIT_REVIEW"
  | "RUN_DRY_RUN";

export type ProductionJobResult = {
  id: string;
  action: ProductionJobAction;
  status: "COMPLETED" | "COMPLETED_WITH_ERRORS";
  summary: { total: number; succeeded: number; failed: number };
  items: Array<{
    product_id: string;
    status: "SUCCEEDED" | "FAILED" | "NOT_EXECUTABLE";
    code: string;
    message: string;
    output: Record<string, unknown>;
  }>;
  created_at: string;
  completed_at: string;
};

export const createProductionJob = (
  action: ProductionJobAction,
  productIds: string[],
  parameters: Record<string, unknown> = {},
) =>
  apiClient.request<ProductionJobResult>("/api/v1/merchandising/production/jobs", {
    method: "POST",
    headers: { "Idempotency-Key": crypto.randomUUID() },
    json: { action, product_ids: productIds, parameters },
  });
