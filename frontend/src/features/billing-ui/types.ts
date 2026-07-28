export type SubscriptionStatus =
  | "trial"
  | "active"
  | "renewal_due"
  | "grace_period"
  | "read_only"
  | "terminated";

export type BillingOverview = {
  billing_mode: "NON_PRODUCTION";
  organization_id: string;
  subscription: {
    plan_code: string;
    status: SubscriptionStatus;
    price_version: string;
    amount_microunits: number;
    currency: string;
    current_period_started_at: string;
    current_period_ends_at: string;
  };
  ai_resource: {
    currency: string;
    balance_microunits: number;
    entries: Array<{
      id: string;
      kind: "reserve" | "settle" | "release" | "adjustment";
      amount_microunits: number;
      price_version: string;
      reference_type: string;
      reference_id: string;
      created_at: string;
    }>;
  };
  storage_resource: {
    total_byte_seconds: number;
    by_category: Record<"original" | "generated" | "frozen" | "export", number>;
    entries: Array<{
      id: string;
      category: "original" | "generated" | "frozen" | "export";
      byte_seconds: number;
      price_version: string;
      object_reference: string;
      recorded_at: string;
    }>;
  };
};
