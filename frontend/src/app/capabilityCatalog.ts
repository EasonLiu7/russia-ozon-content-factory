import capabilityCatalogData from "./capabilityCatalog.data.json";

export type CapabilityStatus = "AVAILABLE" | "CONTEXTUAL" | "PLANNED";

export type ErpContainer = { id: string; label: string };
export type ErpDomain = { id: string; label: string; containerId: string };
export type CapabilityCatalogEntry = {
  id: string; containerId: string; containerLabel: string; domainId: string; domainLabel: string;
  groupId: string; groupLabel: string; label: string; status: CapabilityStatus; route: string | null;
  positioning: string; roles: readonly string[]; businessObjects: readonly string[];
  futureCapabilities: readonly string[]; upstream: readonly string[]; downstream: readonly string[];
  targetStage: string; availableFoundation: readonly string[]; missingCapabilities: readonly string[];
};

export const ERP_CONTAINERS: readonly ErpContainer[] = [
  { id: "workbench", label: "工作台" }, { id: "sourcing", label: "选品与货源" },
  { id: "product-content", label: "商品与内容" }, { id: "listing-store", label: "刊登与店铺" },
  { id: "orders-service", label: "订单与客服" }, { id: "procurement-fulfillment", label: "采购与履约" },
  { id: "automation", label: "自动化" }, { id: "data-finance", label: "数据与财务" },
  { id: "system-ecosystem", label: "系统与生态" },
];

export const ERP_DOMAINS: readonly ErpDomain[] = [
  ["workbench", "工作台", "workbench"], ["market-selection", "市场与选品", "sourcing"], ["source-hub", "货源中心", "sourcing"], ["product-hub", "商品中心", "product-content"], ["content-ai", "内容与 AI", "product-content"], ["pricing-profit", "定价与利润", "listing-store"], ["listing-online-products", "刊登与在线商品", "listing-store"], ["store-operations", "店铺运营", "listing-store"], ["orders-after-sales", "订单与售后", "orders-service"], ["procurement-suppliers", "采购与供应商", "procurement-fulfillment"], ["inventory-warehouse", "库存与仓储", "procurement-fulfillment"], ["logistics-fulfillment", "物流与履约", "procurement-fulfillment"], ["automation-center", "自动化中心", "automation"], ["data-bi", "数据与 BI", "data-finance"], ["finance-settlement", "财务与结算", "data-finance"], ["system-ecosystem", "系统与生态", "system-ecosystem"],
].map(([id, label, containerId]) => ({ id, label, containerId }));

const expectedContainerCounts = [10, 21, 20, 22, 12, 28, 10, 16, 25];
const nonEmptyStringArray = (value: unknown, field: string): value is string[] => {
  if (!Array.isArray(value) || value.length === 0 || value.some((item) => typeof item !== "string" || item.trim() === "")) {
    throw new Error(`能力目录字段 ${field} 必须是非空字符串数组`);
  }
  return true;
};

export function parseCapabilityCatalog(value: unknown): readonly CapabilityCatalogEntry[] {
  if (!Array.isArray(value) || value.length !== 164) {
    throw new Error("能力目录必须包含 164 个入口");
  }
  const ids = new Set<string>();
  const groups = new Set<string>();
  const counts = new Map<string, number>();

  const parsed = value.map((candidate, index) => {
    if (candidate === null || typeof candidate !== "object" || Array.isArray(candidate)) {
      throw new Error(`能力目录第 ${index + 1} 项必须是对象`);
    }
    const entry = candidate as Record<string, unknown>;
    const scalarFields = ["id", "containerId", "containerLabel", "domainId", "domainLabel", "groupId", "groupLabel", "label", "positioning", "targetStage"];
    for (const field of scalarFields) {
      if (typeof entry[field] !== "string" || entry[field].trim() === "") {
        throw new Error(`能力目录字段 ${field} 必须是非空字符串`);
      }
    }
    if (!["AVAILABLE", "CONTEXTUAL", "PLANNED"].includes(entry.status as string)) {
      throw new Error("能力目录 status 非法");
    }
    if (entry.route !== null && typeof entry.route !== "string") {
      throw new Error("能力目录 route 非法");
    }
    for (const field of ["roles", "businessObjects", "futureCapabilities", "upstream", "downstream", "availableFoundation", "missingCapabilities"]) {
      nonEmptyStringArray(entry[field], field);
    }
    const id = entry.id as string;
    if (ids.has(id)) throw new Error("能力目录 ID 必须唯一");
    ids.add(id);
    if (/^终局能力 \d+$/.test(entry.label as string)) throw new Error("能力目录禁止占位标签");
    if ((entry.roles as string[]).includes("对应业务岗位") || (entry.businessObjects as string[]).includes("对应业务对象")) {
      throw new Error("能力目录禁止占位元数据");
    }
    const container = ERP_CONTAINERS.find(({ id: containerId }) => containerId === entry.containerId);
    const domain = ERP_DOMAINS.find(({ id: domainId }) => domainId === entry.domainId);
    if (!container || !domain || domain.containerId !== container.id || container.label !== entry.containerLabel || domain.label !== entry.domainLabel) {
      throw new Error("能力目录容器或领域归属不一致");
    }
    if (entry.status === "AVAILABLE" && entry.route !== "/imports") throw new Error("AVAILABLE 入口必须指向真实 /imports 路由");
    if (entry.status === "PLANNED" && (typeof entry.route !== "string" || !entry.route.startsWith("/workspace/capabilities/"))) throw new Error("PLANNED 入口必须使用能力说明路由");
    if (entry.status === "CONTEXTUAL" && entry.route !== null) throw new Error("CONTEXTUAL 入口不得伪装为全局路由");
    groups.add(`${entry.containerId}:${entry.groupId}`);
    counts.set(entry.containerId as string, (counts.get(entry.containerId as string) ?? 0) + 1);
    return entry as unknown as CapabilityCatalogEntry;
  });

  if (groups.size !== 30) throw new Error("能力目录必须包含 30 个分组");
  ERP_CONTAINERS.forEach((container, index) => {
    if (counts.get(container.id) !== expectedContainerCounts[index]) {
      throw new Error(`容器 ${container.id} 入口数不一致`);
    }
  });
  return parsed;
}

export const CAPABILITY_CATALOG = parseCapabilityCatalog(capabilityCatalogData);
