import { apiClient } from "@/shared/api/client";

import type { ProductSkuListResponse } from "./types";

export interface GetProductSkusInput {
  productId: string;
  signal?: AbortSignal;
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
