import { apiClient } from "@/shared/api/client";
import { createOperationIdempotencyKey } from "@/shared/lib/idempotency";

export type SelectionClassification = "RECOMMENDED" | "WATCH" | "ELIMINATED";

export type SelectionProject = {
  id: string;
  name: string;
  target_market: string;
  target_platform: string;
  presets: string[];
  conditions: Record<string, unknown>;
  gates: Record<string, unknown>;
  status: "ACTIVE" | "ARCHIVED";
  row_version: number;
  created_at: string;
  updated_at: string;
};

export type SelectionRun = {
  id: string;
  project_id: string;
  project_version: number;
  status: "PENDING" | "RUNNING" | "COMPLETED" | "FAILED" | "PARTIAL";
  coverage: { datasets: string[]; notes: string[] };
  total_count: number;
  recommended_count: number;
  watch_count: number;
  eliminated_count: number;
  external_write: false;
  created_at: string;
  completed_at: string | null;
};

export type SelectionResult = {
  id: string;
  run_id: string;
  source_kind: "1688_CAPTURE_SNAPSHOT" | "PLATFORM_PRODUCT";
  source_product_id: string | null;
  snapshot_id: string | null;
  title: string;
  thumbnail_url: string | null;
  supplier_name: string | null;
  purchase_price: string | null;
  score: number;
  classification: SelectionClassification;
  evidence: Record<string, unknown>;
  retention_until: string;
  candidate_id: string | null;
  claimed_master_product_id: string | null;
  row_version: number;
};

export type SelectionProjectInput = Pick<
  SelectionProject,
  "name" | "target_market" | "target_platform" | "presets" | "conditions" | "gates"
>;

export type SelectionClaimResult = {
  result: SelectionResult;
  master_product: {
    id: string;
    product_code: string;
    name: string;
    status: string;
    row_version: number;
  };
  replayed: boolean;
  external_write: false;
};

export const listSelectionProjects = (signal?: AbortSignal) =>
  apiClient.request<{ items: SelectionProject[]; total: number }>("/api/v1/selection/projects", { signal });

export const createSelectionProject = (payload: SelectionProjectInput) =>
  apiClient.request<SelectionProject>("/api/v1/selection/projects", {
    method: "POST",
    json: payload,
    headers: { "Idempotency-Key": createOperationIdempotencyKey() },
  });

export const updateSelectionProject = (projectId: string, payload: SelectionProjectInput & { expected_row_version: number }) =>
  apiClient.request<SelectionProject>(`/api/v1/selection/projects/${projectId}`, { method: "PATCH", json: payload });

export const listSelectionRuns = (projectId?: string, signal?: AbortSignal) =>
  apiClient.request<{ items: SelectionRun[]; total: number }>(
    `/api/v1/selection/runs${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ""}`,
    { signal },
  );

export const createSelectionRun = (projectId: string) =>
  apiClient.request<SelectionRun>(`/api/v1/selection/projects/${projectId}/runs`, {
    method: "POST",
    headers: { "Idempotency-Key": createOperationIdempotencyKey() },
  });

export const listSelectionResults = (runId: string, signal?: AbortSignal) =>
  apiClient.request<{ items: SelectionResult[]; total: number }>(
    `/api/v1/selection/runs/${runId}/results`,
    { signal },
  );

export const claimSelectionResult = (
  resultId: string,
  payload: { product_code: string; name: string; expected_row_version: number },
) => apiClient.request<SelectionClaimResult>(`/api/v1/selection/results/${resultId}/claim`, {
  method: "POST",
  json: payload,
  headers: { "Idempotency-Key": createOperationIdempotencyKey() },
});
