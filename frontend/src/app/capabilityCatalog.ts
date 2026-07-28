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
  ["workbench", "工作台", "workbench"], ["market-selection", "市场与选品", "sourcing"], ["source-hub", "货源中心", "sourcing"], ["product-hub", "商品中心", "product-content"], ["content-ai", "内容与 AI", "product-content"], ["pricing-profit", "定价与利润", "product-content"], ["listing-online-products", "刊登与在线商品", "listing-store"], ["store-operations", "店铺运营", "listing-store"], ["orders-after-sales", "订单与售后", "orders-service"], ["procurement-suppliers", "采购与供应商", "procurement-fulfillment"], ["inventory-warehouse", "库存与仓储", "procurement-fulfillment"], ["logistics-fulfillment", "物流与履约", "procurement-fulfillment"], ["automation-center", "自动化中心", "automation"], ["data-bi", "数据与 BI", "data-finance"], ["finance-settlement", "财务与结算", "data-finance"], ["system-ecosystem", "系统与生态", "system-ecosystem"],
].map(([id, label, containerId]) => ({ id, label, containerId }));

export const CAPABILITY_CATALOG: readonly CapabilityCatalogEntry[] =
  capabilityCatalogData as CapabilityCatalogEntry[];
