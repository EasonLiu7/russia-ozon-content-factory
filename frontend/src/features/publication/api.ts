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

export const createPublicationDryRun = (
  productId: string,
  values: {
    contentPackageId: string;
    imagePackageIds: string;
    storeReference: string;
    categoryId: string;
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
