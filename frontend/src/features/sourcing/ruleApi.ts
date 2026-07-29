import { apiClient } from "@/shared/api/client";
import { createOperationIdempotencyKey } from "@/shared/lib/idempotency";

export type CollectionRule = {
  id: string;
  name: string;
  conditions: Record<string, unknown>;
  enabled: boolean;
  version: number;
};

export type CollectionRun = {
  id: string;
  rule_id: string;
  rule_version: number;
  status: string;
  max_items: number;
  accepted_count: number;
  rejected_count: number;
};

export const listRules = (signal?: AbortSignal) =>
  apiClient.request<CollectionRule[]>("/api/v1/source-collection/rules", { signal });

export const listRuns = (signal?: AbortSignal) =>
  apiClient.request<CollectionRun[]>("/api/v1/source-collection/runs", { signal });

export const createRule = (input: { name: string; conditions: Record<string, unknown> }) =>
  apiClient.request<CollectionRule>("/api/v1/source-collection/rules", {
    method: "POST",
    headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    json: input,
  });

export const toggleRule = (rule: CollectionRule) =>
  apiClient.request<CollectionRule>(`/api/v1/source-collection/rules/${rule.id}`, {
    method: "PATCH",
    json: { enabled: !rule.enabled, expected_version: rule.version },
  });

export const startRule = (rule: CollectionRule) =>
  apiClient.request<CollectionRun>(`/api/v1/source-collection/rules/${rule.id}/runs`, {
    method: "POST",
    headers: { "Idempotency-Key": createOperationIdempotencyKey() },
  });

