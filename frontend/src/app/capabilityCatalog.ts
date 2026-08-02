import rawModel from "./capabilityCatalog.data.json";

export type CapabilityStatus = "AVAILABLE" | "CONTEXTUAL" | "PLANNED";
export type CapabilityImplementationStatus = "IMPLEMENTED" | "PARTIAL" | "NOT_IMPLEMENTED";
export type ErpContainer = { id: string; label: string };
export type ErpDomain = { id: string; label: string; containerId: string };
export type CapabilityCatalogEntry = { id: string; containerId: string; containerLabel: string; domainId: string; domainLabel: string; groupId: string; groupLabel: string; label: string; status: CapabilityStatus; implementationStatus: CapabilityImplementationStatus; route: string | null; positioning: string; roles: readonly string[]; businessObjects: readonly string[]; primaryBusinessObject: string; pageStructure: readonly string[]; completionCriteria: readonly string[]; futureCapabilities: readonly string[]; upstream: readonly string[]; downstream: readonly string[]; targetStage: string; availableFoundation: readonly string[]; missingCapabilities: readonly string[] };
export type Correction = { current: string; recommended: string; reason: string };
export type ProductBoundaryPolicy = { crossSurfaceIsolation: string; internalStaffDefaultAccess: string; supportAccess: string };
export type ErpProductModel = { schemaVersion: string; containers: readonly ErpContainer[]; domains: readonly ErpDomain[]; roles: readonly string[]; businessFlow: readonly string[]; fulfillmentModes: readonly string[]; productBoundaries: readonly string[]; boundaryPolicy: ProductBoundaryPolicy; corrections: readonly Correction[]; entries: readonly CapabilityCatalogEntry[] };

const AVAILABLE_ROUTE_CONTRACT: Readonly<Record<string, string>> = {
  "workbench-006": "/dashboard",
  "workbench-007": "/dashboard",
  "workbench-008": "/dashboard",
  "owned-product-import": "/imports",
  "market-selection-014": "/selection/projects",
  "product-hub-032": "/products/master",
  "product-hub-033": "/products/intake",
  "product-hub-035": "/products/sources",
  "product-hub-036": "/products/mappings",
  "product-hub-040": "/products/quality",
  "source-hub-016": "/sourcing/intake",
  "source-hub-020": "/sourcing/adapter",
  "source-collection-tasks": "/sourcing/tasks",
  "source-hub-021": "/sourcing/rules",
  "source-hub-024": "/sourcing/library",
  "content-ai-042": "/content/drafts",
  "content-ai-044": "/content/images",
  "content-ai-048": "/content/review",
  "pricing-profit-059": "/pricing/simulator",
  "pricing-profit-060": "/pricing/gates",
  "listing-online-products-061": "/publication/readiness",
  "listing-online-products-062": "/platform/products",
  "listing-online-products-063": "/publication/dry-run",
  "store-operations-069": "/store/commerce",
  "store-operations-072": "/insights",
  "store-operations-073": "/insights",
  "orders-after-sales-074": "/orders",
  "orders-after-sales-081": "/insights",
  "orders-after-sales-083": "/orders",
  "logistics-fulfillment-086": "/orders",
  "finance-settlement-130": "/finance",
  "finance-settlement-131": "/finance",
  "finance-settlement-132": "/finance",
  "automation-center-114": "/automation/suggestions",
  "automation-center-118": "/automation/suggestions",
  "automation-center-121": "/automation/suggestions",
  "system-ecosystem-142": "/settings/organization",
  "system-ecosystem-147": "/settings/billing/subscription",
  "system-ecosystem-148": "/settings/billing/ai",
  "system-ecosystem-149": "/settings/billing/storage",
};

const nonEmpty = (value: unknown, field: string): value is string[] => {
  if (!Array.isArray(value) || value.length === 0 || value.some((item) => typeof item !== "string" || item.trim() === "")) throw new Error(`${field} 必须是非空字符串数组`);
  return true;
};

const exactNonEmpty = (value: unknown, field: string, expectedLength: number): value is string[] => {
  if (!nonEmpty(value, field)) return false;
  if (value.length !== expectedLength) throw new Error(`${field} 必须恰好包含 ${expectedLength} 项`);
  return true;
};

const parseBoundaryPolicy = (value: unknown): ProductBoundaryPolicy => {
  if (value === null || typeof value !== "object" || Array.isArray(value)) throw new Error("boundaryPolicy 必须是对象");
  const policy = value as Record<string, unknown>;
  for (const field of ["crossSurfaceIsolation", "internalStaffDefaultAccess", "supportAccess"] as const) {
    if (typeof policy[field] !== "string" || policy[field].trim() === "") throw new Error(`boundaryPolicy.${field} 必须是非空字符串`);
  }
  return policy as ProductBoundaryPolicy;
};

export function parseCapabilityCatalog(value: unknown): ErpProductModel {
  if (value === null || typeof value !== "object" || Array.isArray(value)) throw new Error("能力目录必须是产品模型对象");
  const model = value as Record<string, unknown>;
  if (model.schemaVersion !== "2.0") throw new Error("schemaVersion 非法");
  for (const field of ["containers", "domains", "roles", "businessFlow", "fulfillmentModes", "productBoundaries", "boundaryPolicy", "corrections", "entries"]) if (!(field in model)) throw new Error(`缺少 ${field}`);
  exactNonEmpty(model.roles, "roles", 14);
  exactNonEmpty(model.businessFlow, "businessFlow", 11);
  exactNonEmpty(model.fulfillmentModes, "fulfillmentModes", 3);
  exactNonEmpty(model.productBoundaries, "productBoundaries", 3);
  const boundaryPolicy = parseBoundaryPolicy(model.boundaryPolicy);
  if (!Array.isArray(model.containers) || model.containers.length !== 9 || !Array.isArray(model.domains) || model.domains.length !== 16 || !Array.isArray(model.entries) || model.entries.length !== 164 || !Array.isArray(model.corrections) || model.corrections.length !== 22) throw new Error("产品模型数量非法");
  const containers = model.containers as ErpContainer[], domains = model.domains as ErpDomain[], entries = model.entries as CapabilityCatalogEntry[];
  if (new Set(containers.map(({ id }) => id)).size !== 9 || new Set(domains.map(({ id }) => id)).size !== 16) throw new Error("容器或领域 ID 必须唯一");
  const expected = [10,20,21,22,12,28,11,16,24], ids = new Set<string>(), groups = new Set<string>(), counts = new Map<string, number>();
  for (const entry of entries) {
    for (const field of ["id","containerId","containerLabel","domainId","domainLabel","groupId","groupLabel","label","positioning","targetStage","primaryBusinessObject"]) if (typeof entry[field as keyof CapabilityCatalogEntry] !== "string" || !(entry[field as keyof CapabilityCatalogEntry] as string).trim()) throw new Error(`字段 ${field} 非法`);
    for (const field of ["roles","businessObjects","futureCapabilities","upstream","downstream","availableFoundation","missingCapabilities"] as const) nonEmpty(entry[field], field);
    exactNonEmpty(entry.pageStructure, "pageStructure", 4);
    nonEmpty(entry.completionCriteria, "completionCriteria");
    if (entry.completionCriteria.length < 6) throw new Error("completionCriteria 至少包含 6 项");
    if (!entry.businessObjects.includes(entry.primaryBusinessObject)) throw new Error("primaryBusinessObject 必须属于 businessObjects");
    if (ids.has(entry.id)) throw new Error("ID 必须唯一"); ids.add(entry.id);
    if (/^终局能力 \d+$/.test(entry.label) || entry.roles.includes("对应业务岗位") || entry.businessObjects.includes("对应业务对象")) throw new Error("禁止占位数据");
    const container = containers.find(({ id }) => id === entry.containerId), domain = domains.find(({ id }) => id === entry.domainId);
    if (!container || !domain || domain.containerId !== container.id || container.label !== entry.containerLabel || domain.label !== entry.domainLabel) throw new Error("容器或领域归属不一致");
    if (!["AVAILABLE","CONTEXTUAL","PLANNED"].includes(entry.status)) throw new Error("status 非法");
    if (!["IMPLEMENTED","PARTIAL","NOT_IMPLEMENTED"].includes(entry.implementationStatus)) throw new Error("implementationStatus 非法");
    if (entry.implementationStatus === "IMPLEMENTED" && entry.status === "PLANNED") throw new Error("未提供真实入口的能力不得标记 IMPLEMENTED");
    if (entry.status === "AVAILABLE" && AVAILABLE_ROUTE_CONTRACT[entry.id] !== entry.route) throw new Error("AVAILABLE 路由非法");
    if (entry.status === "CONTEXTUAL" && entry.route !== null) throw new Error("CONTEXTUAL 路由非法");
    if (entry.status === "PLANNED" && (typeof entry.route !== "string" || !entry.route.startsWith("/workspace/capabilities/"))) throw new Error("PLANNED 路由非法");
    groups.add(`${entry.containerId}:${entry.groupId}`); counts.set(entry.containerId, (counts.get(entry.containerId) ?? 0) + 1);
  }
  if (groups.size !== 30 || containers.some((container, index) => counts.get(container.id) !== expected[index])) throw new Error("分组或容器计数非法");
  for (const correction of model.corrections as Correction[]) if (!correction || !correction.current || !correction.recommended || !correction.reason) throw new Error("纠偏记录非法");
  return { ...(model as unknown as ErpProductModel), containers, domains, boundaryPolicy, entries };
}

export const ERP_PRODUCT_MODEL = parseCapabilityCatalog(rawModel);
export const ERP_CONTAINERS = ERP_PRODUCT_MODEL.containers;
export const ERP_DOMAINS = ERP_PRODUCT_MODEL.domains;
export const CAPABILITY_CATALOG = ERP_PRODUCT_MODEL.entries;
