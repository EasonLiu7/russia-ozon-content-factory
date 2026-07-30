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
