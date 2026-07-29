import { apiClient } from "@/shared/api/client";
import { createOperationIdempotencyKey } from "@/shared/lib/idempotency";

export type ImageProviderStatus = {
  enabled: boolean;
  configured: boolean;
  model: string;
  profile: string;
  external_calls_allowed: boolean;
};

export type ImageJob = {
  id: string;
  image_type: string;
  quantity: number;
  prompt: string;
  size: string;
  quality: string;
  estimated_cost_microunits: number;
  price_currency: string;
  status: string;
  failure_code: string | null;
};

export type ImageAsset = {
  id: string;
  generation_job_id: string;
  version: number;
  sha256_hex: string;
  byte_size: number;
  width_px: number | null;
  height_px: number | null;
  quality_findings: Array<Record<string, string>>;
  quality_passed: boolean;
  status: string;
  row_version: number;
};

export type ImagePackage = {
  id: string;
  image_asset_id: string;
  digest: string;
  payload: Record<string, unknown>;
  external_write: false;
};

export const getImageProviderStatus = (signal?: AbortSignal) =>
  apiClient.request<ImageProviderStatus>(
    "/api/v1/image-generation/provider-status",
    { signal },
  );

export const listImageJobs = (productId: string, signal?: AbortSignal) =>
  apiClient.request<ImageJob[]>(
    `/api/v1/products/${encodeURIComponent(productId)}/image-generation-jobs`,
    { signal },
  );

export const listImageAssets = (productId: string, signal?: AbortSignal) =>
  apiClient.request<ImageAsset[]>(
    `/api/v1/products/${encodeURIComponent(productId)}/image-assets`,
    { signal },
  );

export const listImagePackages = (productId: string, signal?: AbortSignal) =>
  apiClient.request<ImagePackage[]>(
    `/api/v1/products/${encodeURIComponent(productId)}/image-packages`,
    { signal },
  );

export const createImageBatch = (
  productId: string,
  contentPackageId: string,
  values: {
    imageTypes: string[];
    quantity: number;
    prompt: string;
    size: string;
    quality: string;
  },
) =>
  apiClient.request<{ jobs: ImageJob[]; estimated_cost_microunits: number }>(
    `/api/v1/products/${encodeURIComponent(productId)}/image-generation-jobs/batch`,
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
      json: {
        items: values.imageTypes.map((imageType) => ({
          content_package_id: contentPackageId,
          sku_id: null,
          image_type: imageType,
          quantity: values.quantity,
          prompt: values.prompt,
          size: values.size,
          quality: values.quality,
          output_format: "png",
        })),
      },
    },
  );

export const startImageJob = (jobId: string) =>
  apiClient.request<{ status: string }>(
    `/api/v1/image-generation-jobs/${encodeURIComponent(jobId)}/start`,
    { method: "POST" },
  );

export const reviewImageAsset = (
  asset: ImageAsset,
  decision: "APPROVE" | "REJECT",
) =>
  apiClient.request<ImageAsset>(
    `/api/v1/image-assets/${encodeURIComponent(asset.id)}/review`,
    {
      method: "POST",
      json: {
        decision,
        reason: decision === "APPROVE" ? "人工确认通过" : "人工确认不符合要求",
        expected_row_version: asset.row_version,
      },
    },
  );

export const freezeImageAsset = (assetId: string) =>
  apiClient.request<ImagePackage>(
    `/api/v1/image-assets/${encodeURIComponent(assetId)}/packages`,
    {
      method: "POST",
      headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    },
  );
