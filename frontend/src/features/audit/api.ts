import { apiClient } from "@/shared/api/client";

import type { AuditEntityType, AuditEventPage } from "./types";

export async function getAuditEvents({
  cursor,
  entityId,
  entityType,
  limit = 20,
  signal,
}: {
  cursor: string | null;
  entityId: string;
  entityType: AuditEntityType;
  limit?: number;
  signal?: AbortSignal;
}): Promise<AuditEventPage> {
  const search = new URLSearchParams({
    entity_id: entityId,
    entity_type: entityType,
    limit: String(limit),
  });
  if (cursor !== null) {
    search.set("cursor", cursor);
  }
  return apiClient.request<AuditEventPage>(
    `/api/v1/audit-events?${search.toString()}`,
    { signal },
  );
}
