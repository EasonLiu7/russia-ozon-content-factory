export type SourceIntakeItemStatus =
  | "WAITING_EXECUTOR"
  | "ACCEPTED"
  | "REUSED"
  | "DUPLICATE"
  | "FAILED";

export type SourceIntakeItem = {
  id: string;
  position: number;
  submitted_url: string;
  canonical_url: string | null;
  source_platform: string | null;
  supplier_product_id: string | null;
  status: SourceIntakeItemStatus;
  source_product_id: string | null;
  snapshot_id: string | null;
  failure_code: string | null;
  row_version: number;
};

export type SourceIntakeTask = {
  id: string;
  mode: "LINKS" | "ADAPTER";
  status: "WAITING_EXECUTOR" | "COMPLETED" | "PARTIAL_FAILED" | "FAILED";
  total_count: number;
  accepted_count: number;
  failed_count: number;
  items: SourceIntakeItem[];
};

export type SourceIntakeTaskList = { tasks: SourceIntakeTask[] };

