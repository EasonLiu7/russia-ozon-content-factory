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

export type QualityResult = {
  passed: boolean;
  findings: Array<{ code: string; field: string; message: string }>;
};

export type ContentPackage = {
  id: string;
  product_id: string;
  content_draft_id: string;
  content_draft_version: number;
  digest: string;
  payload: Record<string, unknown>;
};

export type ExportPreview = {
  mode: "PREVIEW_ONLY";
  external_write: false;
  package_id: string;
  digest: string;
  payload: Record<string, unknown>;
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

export const getContentQuality = (draftId: string, signal?: AbortSignal) =>
  apiClient.request<QualityResult>(
    `/api/v1/content-drafts/${encodeURIComponent(draftId)}/quality`,
    { signal },
  );

export const reviewContentDraft = (
  draftId: string,
  decision: "APPROVE" | "REJECT",
  reason: string,
  expectedRowVersion: number,
) =>
  apiClient.request<ContentDraft>(
    `/api/v1/content-drafts/${encodeURIComponent(draftId)}/review`,
    {
      method: "POST",
      json: {
        decision,
        reason,
        expected_row_version: expectedRowVersion,
      },
    },
  );

export const freezeContentDraft = (draftId: string) =>
  apiClient.request<ContentPackage>(
    `/api/v1/content-drafts/${encodeURIComponent(draftId)}/packages`,
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    },
  );

export const listContentPackages = (productId: string, signal?: AbortSignal) =>
  apiClient.request<ContentPackage[]>(
    `/api/v1/products/${encodeURIComponent(productId)}/content-packages`,
    { signal },
  );

export const getExportPreview = (packageId: string, signal?: AbortSignal) =>
  apiClient.request<ExportPreview>(
    `/api/v1/content-packages/${encodeURIComponent(packageId)}/export-preview`,
    { signal },
  );
