import { apiClient } from "@/shared/api/client";
import { createOperationIdempotencyKey } from "@/shared/lib/idempotency";

import type { SourceIntakeTask, SourceIntakeTaskList } from "./types";


export function listSourceIntakeTasks(signal?: AbortSignal) {
  return apiClient.request<SourceIntakeTaskList>("/api/v1/source-intake/tasks", {
    signal,
  });
}

export function createSourceIntakeTask(sourceUrls: string[]) {
  return apiClient.request<SourceIntakeTask>("/api/v1/source-intake/tasks", {
    method: "POST",
    headers: { "Idempotency-Key": createOperationIdempotencyKey() },
    json: { source_urls: sourceUrls },
  });
}

