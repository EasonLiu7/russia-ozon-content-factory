import { apiClient } from "@/shared/api/client";
import type { ImportManifestCandidate } from "./types";

export interface UploadBatchDeclaration {
  clientId: string;
  filename: string;
  contentType: string;
  byteSize: number;
  sha256: string;
}

export interface UploadBatchItemResponse {
  client_id: string;
  object_key: string;
  checksum_sha256_base64: string;
  status: string;
  failure_code?: string | null;
  result?: string | null;
  upload_url?: string | null;
  required_headers?: Readonly<Record<string, string>> | null;
  expires_at?: string | null;
}

export interface UploadBatchResponse {
  batch_id: string;
  snapshot_id: string;
  status: string;
  cleanup_after: string;
  items: readonly UploadBatchItemResponse[];
}

export interface ImportJobResponse {
  id: string;
  status: string;
  status_url: string;
  retry_count: number;
  next_retry_at: string | null;
  snapshot_id: string | null;
  snapshot_reused: boolean | null;
  error: { code: string } | null;
  created_at: string;
  updated_at: string;
}

interface RequestSignal {
  signal?: AbortSignal;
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
