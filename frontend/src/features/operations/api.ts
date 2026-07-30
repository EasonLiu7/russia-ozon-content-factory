import { apiClient } from "@/shared/api/client";
import { createOperationIdempotencyKey } from "@/shared/lib/idempotency";

export type PlatformProduct = {
  id: string;
  store_id: string;
  platform_code: string;
  external_product_id: string;
  external_offer_id: string | null;
  name: string;
  description_category_id: string | null;
  type_id: string | null;
  visibility: string | null;
  is_archived: boolean;
  moderation_status: string | null;
  moderation_message: string | null;
  barcodes: string[];
  attributes: Array<Record<string, unknown>>;
  media_urls: string[];
  observed_at: string;
};

export type PlatformProductPage = {
  items: PlatformProduct[];
  total: number;
};

export const listPlatformProducts = (signal?: AbortSignal) =>
  apiClient.request<PlatformProductPage>("/api/v1/operations/products", {
    signal,
  });

export const requestOzonCatalogSync = () =>
  apiClient.request<{ status: "QUEUED"; external_write: false }>(
    "/api/v1/operations/ozon/catalog-sync",
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    },
  );

export type CommercePrice = {
  external_product_id: string;
  external_offer_id: string | null;
  currency_code: string | null;
  retail_price: string | null;
  marketing_price: string | null;
  old_price: string | null;
  min_price: string | null;
  observed_at: string;
};

export type CommerceInventory = {
  external_product_id: string;
  external_offer_id: string | null;
  external_sku_id: string;
  stock_type: string;
  present_quantity: number;
  reserved_quantity: number;
  observed_at: string;
};

export type CommerceWarehouse = {
  external_warehouse_id: string;
  display_name: string;
  warehouse_type: string;
  status: string;
  observed_at: string;
};

export type CommercePromotion = {
  external_action_id: string;
  title: string;
  starts_at: string | null;
  ends_at: string | null;
  participating_products_count: number;
  potential_products_count: number;
  observed_at: string;
};

export type CommerceObservation = {
  prices: CommercePrice[];
  inventory: CommerceInventory[];
  warehouses: CommerceWarehouse[];
  promotions: CommercePromotion[];
};

export const getCommerceObservation = (signal?: AbortSignal) =>
  apiClient.request<CommerceObservation>("/api/v1/operations/commerce", {
    signal,
  });

export const requestOzonCommerceSync = () =>
  apiClient.request<{ status: "QUEUED"; external_write: false }>(
    "/api/v1/operations/ozon/commerce-sync",
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    },
  );

export type FulfillmentOrder = {
  external_posting_number: string;
  external_order_id: string | null;
  fulfillment_mode: string;
  status: string;
  substatus: string | null;
  cancellation_reason: string | null;
  in_process_at: string | null;
  shipment_at: string | null;
  delivered_at: string | null;
  products: Array<Record<string, unknown>>;
  observed_at: string;
};

export type ReturnCase = {
  external_return_id: string;
  external_posting_number: string | null;
  status: string;
  return_reason: string | null;
  return_date: string | null;
  refund_amount: string | null;
  currency_code: string | null;
  observed_at: string;
};

export type FulfillmentObservation = {
  orders: FulfillmentOrder[];
  returns: ReturnCase[];
};

export const getFulfillmentObservation = (signal?: AbortSignal) =>
  apiClient.request<FulfillmentObservation>("/api/v1/operations/fulfillment", {
    signal,
  });

export const requestOzonFulfillmentSync = () =>
  apiClient.request<{ status: "QUEUED"; external_write: false }>(
    "/api/v1/operations/ozon/fulfillment-sync",
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    },
  );

export type FinanceTransaction = {
  external_operation_id: string;
  external_posting_number: string | null;
  operation_type: string;
  operation_name: string | null;
  transaction_type: string | null;
  accruals_for_sale: string;
  sale_commission: string;
  amount: string;
  operation_at: string | null;
  observed_at: string;
};

export type FinanceSummary = {
  transactions: FinanceTransaction[];
  gross_sales: string;
  commission_total: string;
  platform_net_result: string;
  transaction_count: number;
  latest_observed_at: string | null;
};

export const getFinanceSummary = (signal?: AbortSignal) =>
  apiClient.request<FinanceSummary>("/api/v1/operations/finance", { signal });

export const requestOzonFinanceSync = () =>
  apiClient.request<{ status: "QUEUED"; external_write: false }>(
    "/api/v1/operations/ozon/finance-sync",
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    },
  );

export type InsightObservation = {
  source_type: string;
  external_key: string;
  label: string;
  status: string | null;
  numeric_value: string | null;
  details: Record<string, unknown>;
  observed_at: string;
};

export type InsightSummary = {
  availability: Record<string, string>;
  observations: InsightObservation[];
  latest_observed_at: string | null;
};

export const getInsightSummary = (signal?: AbortSignal) =>
  apiClient.request<InsightSummary>("/api/v1/operations/insights", { signal });

export const requestOzonInsightsSync = () =>
  apiClient.request<{ status: "QUEUED"; external_write: false }>(
    "/api/v1/operations/ozon/insights-sync",
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    },
  );

export type OperationsDashboard = {
  generated_at: string;
  metrics: {
    products: number;
    orders: number;
    returns: number;
    failed_syncs: number;
    low_stock: number;
    platform_net_result: string;
  };
  freshness: Array<{
    resource_type: string;
    watermark_at: string | null;
    updated_at: string;
    status: "FRESH" | "STALE";
  }>;
  alerts: Array<{
    code: string;
    severity: "HIGH" | "MEDIUM" | "LOW";
    title: string;
    count: number;
    recommended_action: string;
  }>;
};

export const getOperationsDashboard = (signal?: AbortSignal) =>
  apiClient.request<OperationsDashboard>("/api/v1/operations/dashboard", { signal });

export type AutomationSuggestion = {
  id: string;
  suggestion_key: string;
  category: string;
  title: string;
  rationale: string;
  proposed_action: string;
  risk_level: string;
  status: "PROPOSED" | "APPROVED" | "REJECTED" | "EXPIRED";
  external_write: false;
  execution_enabled: false;
  created_at: string;
};

export const listAutomationSuggestions = (signal?: AbortSignal) =>
  apiClient.request<{
    items: AutomationSuggestion[];
    execution_enabled: false;
    external_write: false;
  }>("/api/v1/operations/automation/suggestions", { signal });

export const decideAutomationSuggestion = (
  suggestionId: string,
  decision: "APPROVE" | "REJECT",
) =>
  apiClient.request<AutomationSuggestion>(
    `/api/v1/operations/automation/suggestions/${encodeURIComponent(suggestionId)}/decision`,
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
      json: { decision },
    },
  );
