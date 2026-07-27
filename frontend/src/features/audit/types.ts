export type AuditEntityType = "import_job" | "sku_production_config";

export type AuditEvent = {
  id: string;
  action: string;
  entity_type: AuditEntityType;
  entity_id: string;
  request_id: string;
  before_digest: string | null;
  after_digest: string | null;
  context: Record<string, unknown>;
  created_at: string;
};

export type AuditEventPage = {
  items: readonly AuditEvent[];
  next_cursor: string | null;
};
