import { apiClient } from "@/shared/api/client";

import type { BillingOverview } from "./types";

export function getBillingOverview(): Promise<BillingOverview> {
  return apiClient.request("/api/v1/billing/overview");
}
