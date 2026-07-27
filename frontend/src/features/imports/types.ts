export const IMPORT_FILE_LIMITS = {
  maxFileCount: 200,
  maxFileBytes: 50 * 1024 * 1024,
  maxTotalBytes: 2 * 1024 * 1024 * 1024,
} as const;

export type ImportAssetKind =
  | "product_image"
  | "detail_image"
  | "instruction_image"
  | "sku_image"
  | "package_image";

export type ImportAssetContentType =
  | "image/jpeg"
  | "image/png"
  | "image/webp";

export interface ImportManifestAsset {
  client_id: string;
  kind: ImportAssetKind;
  filename: string;
  sha256: string;
  content_type: ImportAssetContentType;
  byte_size: number;
  source_url?: string;
  width_px?: number;
  height_px?: number;
}

export interface ImportManifestSku {
  attributes: readonly unknown[];
  asset_client_ids: readonly string[];
  supplier_sku_id?: string;
  supplier_sku_name_zh?: string;
  price_cny?: string;
  minimum_order_quantity?: number;
}

export interface ImportManifestCandidate {
  schema_version: "1.1";
  source: Readonly<Record<string, unknown>>;
  product: Readonly<Record<string, unknown>>;
  skus: readonly ImportManifestSku[];
  assets: readonly ImportManifestAsset[];
  video_sources?: readonly unknown[];
}

export interface PreflightImportFile {
  clientId: string;
  file: File;
  sha256: string;
}

export interface ImportFilesPreflightResult {
  items: readonly PreflightImportFile[];
  totalBytes: number;
}

export interface ImportFilesPreflightOptions {
  concurrency?: number;
  signal?: AbortSignal;
}
