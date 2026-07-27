import { apiClient } from "@/shared/api/client";

import type {
  BatchProductionResponse,
  ProductionConfigResponse,
  ProductionSubmissionItem,
  ProductSkuListResponse,
} from "./types";

export interface GetProductSkusInput {
  productId: string;
  signal?: AbortSignal;
}

function submissionPayload(item: ProductionSubmissionItem) {
  return {
    expected_version: item.expectedVersion,
    selection_status: item.draft.selectionStatus,
    quantities: item.draft.quantities,
    insufficient_reason: item.draft.insufficientReason,
  };
}

export async function updateSkuProductionConfig({
  idempotencyKey,
  item,
  signal,
}: {
  idempotencyKey: string;
  item: ProductionSubmissionItem;
  signal?: AbortSignal;
}): Promise<ProductionConfigResponse> {
  return apiClient.request<ProductionConfigResponse>(
    `/api/v1/skus/${encodeURIComponent(item.skuId)}/production-config`,
    {
      headers: { "Idempotency-Key": idempotencyKey },
      json: submissionPayload(item),
      method: "PATCH",
      signal,
    },
  );
}

export async function batchUpdateSkuProductionConfigs({
  idempotencyKey,
  items,
  signal,
}: {
  idempotencyKey: string;
  items: readonly ProductionSubmissionItem[];
  signal?: AbortSignal;
}): Promise<BatchProductionResponse> {
  return apiClient.request<BatchProductionResponse>(
    "/api/v1/skus/batch-production-config",
    {
      headers: { "Idempotency-Key": idempotencyKey },
      json: {
        items: items.map((item) => ({
          sku_id: item.skuId,
          ...submissionPayload(item),
        })),
      },
      method: "POST",
      signal,
    },
  );
}

export async function getProductSkus({
  productId,
  signal,
}: GetProductSkusInput): Promise<ProductSkuListResponse> {
  return apiClient.request<ProductSkuListResponse>(
    `/api/v1/products/${encodeURIComponent(productId)}/skus`,
    { signal },
  );
}
