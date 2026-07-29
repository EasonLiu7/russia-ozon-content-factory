export type FactScope = "PRODUCT" | "SKU";
export type FactStatus = "PENDING" | "CONFIRMED" | "REJECTED";

export type ProductFact = {
  id: string;
  product_id: string;
  sku_id: string | null;
  fact_key: string;
  value: string;
  normalized_value: string;
  unit: string | null;
  language: string;
  scope: FactScope;
  source_kind: string;
  source_ref: string;
  confidence: number;
  high_risk: boolean;
  status: FactStatus;
  row_version: number;
};

export type FactListResponse = {
  facts: ProductFact[];
  conflicting_fact_ids: string[];
  summary: {
    total: number;
    pending: number;
    confirmed: number;
    rejected: number;
    conflicts: number;
  };
};

export type CreateFactInput = {
  fact_key: string;
  value: string;
  normalized_value: string;
  unit: string | null;
  language: string;
  scope: FactScope;
  sku_id: string | null;
  source_kind: string;
  source_ref: string;
  confidence: number;
  high_risk: boolean;
};

export type FactPackage = {
  id: string;
  product_id: string;
  version: number;
  digest: string;
  fact_count: number;
  payload: Record<string, unknown>;
};

