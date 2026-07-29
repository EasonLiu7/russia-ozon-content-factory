import { apiClient } from "@/shared/api/client";
import { createOperationIdempotencyKey } from "@/shared/lib/idempotency";

export type ContentDraft = {
  id: string;
  product_id: string;
  fact_package_id: string;
  fact_package_version: number;
  version: number;
  language: string;
  provider_mode: string;
  prompt_version: string;
  title: string;
  bullets: string[];
  description: string;
  specifications: Record<string, string>;
  blockers: string[];
  status: string;
  row_version: number;
};

export const listContentDrafts = (productId: string, signal?: AbortSignal) =>
  apiClient.request<ContentDraft[]>(
    `/api/v1/products/${encodeURIComponent(productId)}/content-drafts`,
    { signal },
  );

export const generateContentDraft = (productId: string, factPackageId: string) =>
  apiClient.request<ContentDraft>(
    `/api/v1/products/${encodeURIComponent(productId)}/content-drafts`,
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
      json: { fact_package_id: factPackageId },
    },
  );
