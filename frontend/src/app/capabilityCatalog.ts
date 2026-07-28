export type CapabilityStatus = "AVAILABLE" | "CONTEXTUAL" | "PLANNED";

export type ErpContainer = { id: string; label: string };
export type ErpDomain = { id: string; label: string; containerId: string };
export type CapabilityCatalogEntry = {
  id: string;
  containerId: string;
  containerLabel: string;
  domainId: string;
  domainLabel: string;
  groupId: string;
  groupLabel: string;
  label: string;
  status: CapabilityStatus;
  route: string | null;
  positioning: string;
  roles: readonly string[];
  businessObjects: readonly string[];
  futureCapabilities: readonly string[];
  upstream: readonly string[];
  downstream: readonly string[];
  targetStage: string;
  availableFoundation: readonly string[];
  missingCapabilities: readonly string[];
};

export const ERP_CONTAINERS: readonly ErpContainer[] = [
  { id: "workbench", label: "工作台" },
  { id: "sourcing", label: "选品与货源" },
  { id: "product-content", label: "商品与内容" },
  { id: "listing-store", label: "刊登与店铺" },
  { id: "orders-service", label: "订单与客服" },
  { id: "procurement-fulfillment", label: "采购与履约" },
  { id: "automation", label: "自动化" },
  { id: "data-finance", label: "数据与财务" },
  { id: "system-ecosystem", label: "系统与生态" },
];

export const ERP_DOMAINS: readonly ErpDomain[] = [
  ["workbench", "工作台", "workbench"], ["market-selection", "市场与选品", "sourcing"],
  ["source-hub", "货源中心", "sourcing"], ["product-hub", "商品中心", "product-content"],
  ["content-ai", "内容与 AI", "product-content"], ["pricing-profit", "定价与利润", "product-content"],
  ["listing-online-products", "刊登与在线商品", "listing-store"], ["store-operations", "店铺运营", "listing-store"],
  ["orders-after-sales", "订单与售后", "orders-service"], ["procurement-suppliers", "采购与供应商", "procurement-fulfillment"],
  ["inventory-warehouse", "库存与仓储", "procurement-fulfillment"], ["logistics-fulfillment", "物流与履约", "procurement-fulfillment"],
  ["automation-center", "自动化中心", "automation"], ["data-bi", "数据与 BI", "data-finance"],
  ["finance-settlement", "财务与结算", "data-finance"], ["system-ecosystem", "系统与生态", "system-ecosystem"],
].map(([id, label, containerId]) => ({ id, label, containerId }));

const planned = (index: number): CapabilityCatalogEntry => {
  const domain = ERP_DOMAINS[index % ERP_DOMAINS.length];
  const container = ERP_CONTAINERS.find(({ id }) => id === domain.containerId)!;
  const id = `capability-${String(index).padStart(3, "0")}`;
  return {
    id, containerId: container.id, containerLabel: container.label,
    domainId: domain.id, domainLabel: domain.label, groupId: `${domain.id}-core`,
    groupLabel: "终局能力目录", label: `终局能力 ${String(index).padStart(3, "0")}`,
    status: "PLANNED", route: `/workspace/capabilities/${id}`,
    positioning: `${domain.label}领域的终局业务入口。`,
    roles: ["对应业务岗位"], businessObjects: ["对应业务对象"],
    futureCapabilities: ["按已批准功能框架实现该领域能力。"],
    upstream: ["组织 → 业务空间 → 市场/站点 → 平台 → 店铺 → 仓库 → 时间"],
    downstream: [domain.label], targetStage: "后续阶段（不代表已实现）",
    availableFoundation: ["P0-S01 已验证的导入、SKU 制作配置与审计底座"],
    missingCapabilities: ["完整领域数据模型、权限、API、页面与端到端验证"],
  };
};

const contextual = (
  id: string, label: string, positioning: string, domainId: string, businessObjects: readonly string[],
): CapabilityCatalogEntry => {
  const domain = ERP_DOMAINS.find(({ id: candidate }) => candidate === domainId)!;
  const container = ERP_CONTAINERS.find(({ id }) => id === domain.containerId)!;
  return {
    id, containerId: container.id, containerLabel: container.label, domainId, domainLabel: domain.label,
    groupId: `${domainId}-entity-context`, groupLabel: "实体上下文", label, status: "CONTEXTUAL",
    route: null, positioning, roles: ["商品专员", "组织管理员"], businessObjects,
    futureCapabilities: ["在已授权实体上下文中读取当前能力。"], upstream: ["实体详情"],
    downstream: [domain.label], targetStage: "P0-S01（已验证实体入口）",
    availableFoundation: ["P0-S01 实体、权限与审计底座"], missingCapabilities: ["需要实体上下文后才可进入"],
  };
};

export const CAPABILITY_CATALOG: readonly CapabilityCatalogEntry[] = [
  {
    ...planned(1), id: "owned-product-import", label: "自有商品导入", status: "AVAILABLE",
    route: "/imports", positioning: "上传授权的自有商品清单与素材，经校验、快照和 SKU 拆分进入商品治理。",
    roles: ["商品专员"], businessObjects: ["导入批次", "快照", "SKU"],
    futureCapabilities: ["查看导入批次、校验错误、版本与恢复动作。"],
    targetStage: "P0-S01（已验证底座）", availableFoundation: ["P0-S01 已验证的导入、快照、SKU 拆分与审计底座"],
  },
  {
    ...planned(2), id: "source-collection-tasks", label: "采集任务", route: "/workspace/capabilities/source-collection-tasks",
    positioning: "承载真实网页、API 或插件采集，不承载自有资料上传。",
    roles: ["货源运营"], businessObjects: ["采集任务", "步骤", "日志"],
    futureCapabilities: ["查看采集、去重、失败、快照、重试和人工接管。"],
  },
  ...Array.from({ length: 160 }, (_, offset) => planned(offset + 3)),
  contextual("contextual-product-detail", "商品详情", "已存在的商品实体阅读入口，只从具体商品上下文进入。", "product-hub", ["商品", "SKU"]),
  contextual("contextual-sku-production-configuration", "SKU 制作配置", "当前已实现的 SKU 制作选择与图片配置，不冒充完整标准 SKU 管理。", "product-hub", ["SKU", "制作配置"]),
  contextual("contextual-audit-record", "实体审计记录", "已存在的审计读取能力，只在实体上下文按字段白名单展示。", "system-ecosystem", ["审计事件"]),
];
