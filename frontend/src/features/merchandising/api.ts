import { apiClient } from "@/shared/api/client";

export type MasterVariant = {
  id: string;
  sku_code: string;
  option_values: Record<string, unknown>;
  barcode: string | null;
  status: string;
};

export type ProductSource = {
  id: string;
  source_type: string;
  external_id: string;
  url: string | null;
  supplier_name: string | null;
  is_primary: boolean;
  purchase_price: string | null;
  currency: string;
  source_snapshot: Record<string, unknown>;
};

export type MasterProduct = {
  id: string;
  product_code: string;
  name: string;
  brand: string | null;
  default_language: string;
  status: string;
  row_version: number;
  variants: MasterVariant[];
  sources: ProductSource[];
  platform_mappings: Array<{ platform: string; category_id: string; type_id: string | null }>;
  revisions: Array<{ id: string; revision_type: string; snapshot: Record<string, unknown> }>;
  readiness: {
    has_primary_source: boolean;
    mapped_platforms: string[];
    listing_ready: boolean;
  };
};

export const listMasterProducts = (signal?: AbortSignal) =>
  apiClient.request<{ items: MasterProduct[]; total: number }>(
    "/api/v1/merchandising/products",
    { signal },
  );
