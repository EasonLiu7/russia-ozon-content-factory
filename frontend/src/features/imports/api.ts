import { apiClient } from "@/shared/api/client";
import type { ImportManifestCandidate } from "./types";

export interface UploadBatchDeclaration {
  clientId: string;
  filename: string;
  contentType: string;
  byteSize: number;
  sha256: string;
}

export type UploadBatchStatus =
  | "open"
  | "partially_uploaded"
  | "ready_to_confirm"
  | "confirmed"
  | "blocked"
  | "expired";

export type UploadBatchItemStatus =
  | "pending"
  | "uploaded"
  | "confirmed"
  | "failed_integrity"
  | "expired"
  | "cleanup_pending"
  | "cleaned";

export type UploadBatchItemResult =
  | "confirmed"
  | "failed_integrity"
  | "object_not_found"
  | "storage_unavailable"
  | "invalid_state";

export interface UploadBatchItemResponse {
  client_id: string;
  object_key: string;
  checksum_sha256_base64: string;
  status: UploadBatchItemStatus;
  failure_code?: string;
  result?: UploadBatchItemResult;
  upload_url?: string;
  required_headers?: Readonly<Record<string, string>>;
  expires_at?: string;
}

export interface UploadBatchResponse {
  batch_id: string;
  snapshot_id: string;
  status: UploadBatchStatus;
  cleanup_after: string;
  items: readonly UploadBatchItemResponse[];
}

export type ImportJobStatus =
  | "UPLOADING"
  | "READY_TO_CONFIRM"
  | "QUEUED"
  | "VALIDATING"
  | "SPLITTING_SKUS"
  | "SUCCEEDED"
  | "FAILED_RETRYABLE"
  | "FAILED_BLOCKED";

export interface ImportJobResponse {
  id: string;
  status: ImportJobStatus;
  status_url: string;
  retry_count: number;
  next_retry_at?: string;
  snapshot_id?: string;
  snapshot_reused?: boolean;
  error?: { code: string };
  created_at: string;
  updated_at: string;
}

export interface ImportJobListItem {
  id: string;
  status: ImportJobStatus;
  supplier_product_id: string;
  title_zh: string;
  declared_asset_count: number;
  declared_sku_count: number;
  snapshot_id: string | null;
  source_product_id: string | null;
  retry_count: number;
  next_retry_at: string | null;
  error_code: string | null;
  last_error_request_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ImportJobListPage {
  items: readonly ImportJobListItem[];
  next_cursor: string | null;
}

interface RequestSignal {
  signal?: AbortSignal;
}

export interface ListImportsInput extends RequestSignal {
  cursor?: string | null;
  limit?: number;
  status?: ImportJobStatus | null;
}

export async function listImports({
  cursor = null,
  limit = 20,
  signal,
  status = null,
}: ListImportsInput = {}): Promise<ImportJobListPage> {
  const query = new URLSearchParams({ limit: String(limit) });
  if (cursor) {
    query.set("cursor", cursor);
  }
  if (status) {
    query.set("status", status);
  }
  return apiClient.request<ImportJobListPage>(
    `/api/v1/imports?${query.toString()}`,
    { signal },
  );
}

export interface CreateUploadBatchInput extends RequestSignal {
  supplierProductId: string;
  items: readonly UploadBatchDeclaration[];
  idempotencyKey: string;
}

export async function createUploadBatch({
  supplierProductId,
  items,
  idempotencyKey,
  signal,
}: CreateUploadBatchInput): Promise<UploadBatchResponse> {
  return apiClient.request<UploadBatchResponse>(
    "/api/v1/storage/upload-batches",
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      json: {
        supplier_product_id: supplierProductId,
        items: items.map((item) => ({
          client_id: item.clientId,
          filename: item.filename,
          content_type: item.contentType,
          byte_size: item.byteSize,
          sha256: item.sha256,
        })),
      },
      signal,
    },
  );
}

export interface UploadBatchActionInput extends RequestSignal {
  batchId: string;
  clientIds: readonly string[];
}

export async function refreshUploadBatch({
  batchId,
  clientIds,
  signal,
}: UploadBatchActionInput): Promise<UploadBatchResponse> {
  return apiClient.request<UploadBatchResponse>(
    `/api/v1/storage/upload-batches/${encodeURIComponent(batchId)}/refresh`,
    {
      method: "POST",
      json: { client_ids: clientIds },
      signal,
    },
  );
}

export async function confirmUploadBatch({
  batchId,
  clientIds,
  signal,
}: UploadBatchActionInput): Promise<UploadBatchResponse> {
  return apiClient.request<UploadBatchResponse>(
    `/api/v1/storage/upload-batches/${encodeURIComponent(batchId)}/confirm`,
    {
      method: "POST",
      json: { client_ids: clientIds },
      signal,
    },
  );
}

export interface CreateImportInput extends RequestSignal {
  uploadBatchId: string;
  manifest: ImportManifestCandidate;
  idempotencyKey: string;
}

export async function createImport({
  uploadBatchId,
  manifest,
  idempotencyKey,
  signal,
}: CreateImportInput): Promise<ImportJobResponse> {
  return apiClient.request<ImportJobResponse>("/api/v1/imports", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    json: {
      upload_batch_id: uploadBatchId,
      manifest,
    },
    signal,
  });
}

export interface ConfirmImportInput extends RequestSignal {
  importId: string;
  idempotencyKey: string;
}

export async function confirmImport({
  importId,
  idempotencyKey,
  signal,
}: ConfirmImportInput): Promise<ImportJobResponse> {
  return apiClient.request<ImportJobResponse>(
    `/api/v1/imports/${encodeURIComponent(importId)}/confirm`,
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      signal,
    },
  );
}

export interface GetImportInput extends RequestSignal {
  importId: string;
}

export async function getImport({
  importId,
  signal,
}: GetImportInput): Promise<ImportJobResponse> {
  return apiClient.request<ImportJobResponse>(
    `/api/v1/imports/${encodeURIComponent(importId)}`,
    { signal },
  );
}
