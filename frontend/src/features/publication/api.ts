import { apiClient } from "@/shared/api/client";
import { createOperationIdempotencyKey } from "@/shared/lib/idempotency";

export type PublicationDryRun = {
  id: string;
  platform: "OZON";
  store_reference: string;
  payload: Record<string, unknown>;
  validations: Array<{ code: string; severity: string }>;
  digest: string;
  status: "READY" | "BLOCKED";
  mode: "DRY_RUN";
  external_write: false;
};

export type OzonProviderStatus = {
  enabled: boolean;
  configured: boolean;
  connected: boolean;
  store_reference: string;
  seller_id: string | null;
  seller_name: string | null;
  warehouse_count: number;
  external_write: false;
};

export const getOzonProviderStatus = (signal?: AbortSignal) =>
  apiClient.request<OzonProviderStatus>("/api/v1/ozon/provider-status", {
    signal,
  });

export const createPublicationDryRun = (
  productId: string,
  values: {
    contentPackageId: string;
    imagePackageIds: string;
    storeReference: string;
    categoryId: string;
    typeId: string;
    offerId: string;
    price: number;
  },
) =>
  apiClient.request<PublicationDryRun>(
    `/api/v1/products/${encodeURIComponent(productId)}/publication-dry-runs`,
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
      json: {
        content_package_id: values.contentPackageId,
        image_package_ids: values.imagePackageIds
          .split(/[\s,]+/u)
          .filter(Boolean),
        platform: "OZON",
        store_reference: values.storeReference,
        category_id: values.categoryId,
        type_id: values.typeId,
        offer_id: values.offerId,
        price: values.price,
        currency: "RUB",
      },
    },
  );

export const listPublicationDryRuns = (
  productId: string,
  signal?: AbortSignal,
) =>
  apiClient.request<PublicationDryRun[]>(
    `/api/v1/products/${encodeURIComponent(productId)}/publication-dry-runs`,
    { signal },
  );
