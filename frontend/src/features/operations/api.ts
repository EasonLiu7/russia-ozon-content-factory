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
