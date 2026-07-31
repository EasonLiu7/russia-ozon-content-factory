import { apiClient } from "@/shared/api/client";
import { createOperationIdempotencyKey } from "@/shared/lib/idempotency";

import type {
  CreateFactInput,
  FactListResponse,
  FactPackage,
  ProductFact,
} from "./types";


const productPath = (productId: string) =>
  `/api/v1/products/${encodeURIComponent(productId)}`;

export function getProductFacts(productId: string, signal?: AbortSignal) {
  return apiClient.request<FactListResponse>(`${productPath(productId)}/facts`, {
    signal,
  });
}

export function createProductFact(productId: string, input: CreateFactInput) {
  return apiClient.request<ProductFact>(`${productPath(productId)}/facts`, {
    method: "POST",
    headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    json: input,
  });
}

export function decideProductFact({
  action,
  expectedVersion,
  factId,
  productId,
  reason,
}: {
  action: "CONFIRM" | "REJECT";
  expectedVersion: number;
  factId: string;
  productId: string;
  reason: string;
}) {
  return apiClient.request<ProductFact>(
    `${productPath(productId)}/facts/${encodeURIComponent(factId)}/decisions`,
    {
      method: "POST",
      json: {
        action,
        expected_version: expectedVersion,
        reason,
      },
    },
  );
}

export function resolveProductFactConflict({
  chosen,
  competing,
  productId,
}: {
  chosen: ProductFact;
  competing: ProductFact[];
  productId: string;
}) {
  return apiClient.request<ProductFact>(
    `${productPath(productId)}/fact-conflicts/resolve`,
    {
      method: "POST",
      json: {
        chosen_fact_id: chosen.id,
        competing_fact_ids: competing.map((item) => item.id),
        expected_versions: Object.fromEntries(
          [chosen, ...competing].map((item) => [item.id, item.row_version]),
        ),
        reason: "人工裁决冲突事实",
      },
    },
  );
}

export function freezeProductFactPackage(productId: string) {
  return apiClient.request<FactPackage>(
    `${productPath(productId)}/fact-packages`,
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    },
  );
}

export function listProductFactPackages(productId: string, signal?: AbortSignal) {
  return apiClient.request<FactPackage[]>(
    `${productPath(productId)}/fact-packages`,
    { signal },
  );
}
