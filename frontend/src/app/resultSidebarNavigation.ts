import {
  BadgeDollarSign,
  BellRing,
  Bot,
  Boxes,
  Building2,
  Calculator,
  ChartNoAxesCombined,
  CircleDollarSign,
  ClipboardCheck,
  CloudUpload,
  Download,
  FileImage,
  Headphones,
  Languages,
  LayoutDashboard,
  Megaphone,
  PackageCheck,
  PackageSearch,
  ReceiptText,
  RefreshCw,
  Search,
  ShoppingBag,
  ShoppingCart,
  Store,
  Truck,
  Upload,
  Warehouse,
  type LucideIcon,
} from "lucide-react";

import type {
  ResolvedNavigationGroup,
  ResolvedNavigationItem,
} from "./navigation";
import type { OperationalNavigationAreaId } from "./navigationPresentation";

export type ResultSidebarEntry = {
  activeCapabilityIds?: readonly string[];
  activePathPrefixes?: readonly string[];
  capabilityId: string;
  icon: LucideIcon;
  id: string;
  label: string;
};

export type ResultSidebarDomain = {
  entries: readonly ResultSidebarEntry[];
  id: OperationalNavigationAreaId;
  label: string;
};

export type ResolvedResultSidebarEntry = Omit<
  ResolvedNavigationItem,
  "icon" | "id" | "label" | "navigationAreaId"
> &
  ResultSidebarEntry & {
    navigationAreaId: OperationalNavigationAreaId;
  };

/**
 * 官网常驻侧边栏的唯一展示合同。
 *
 * 164 个能力目录仍是产品能力、权限、状态页与深链的底层真源；这里仅定义
 * 日常操作所需的 27 个结果域入口，避免把内部能力目录直接倾倒给用户。
 */
export const RESULT_SIDEBAR_NAVIGATION: readonly ResultSidebarDomain[] = [
  {
    id: "home",
    label: "首页",
    entries: [
      {
        id: "home-workbench",
        label: "工作台",
        capabilityId: "workbench-006",
        icon: LayoutDashboard,
      },
    ],
  },
  {
    id: "products",
    label: "产品",
    entries: [
      {
        id: "products-selection",
        label: "选品",
        capabilityId: "market-selection-014",
        icon: Search,
      },
      {
        id: "products-sourcing",
        label: "采集",
        capabilityId: "source-hub-016",
        icon: Download,
        activePathPrefixes: ["/imports"],
      },
      {
        id: "products-candidates",
        label: "候选商品",
        capabilityId: "product-hub-033",
        icon: PackageSearch,
      },
      {
        id: "products-standard-products",
        label: "标准商品",
        capabilityId: "product-hub-032",
        icon: Boxes,
      },
      {
        id: "products-content",
        label: "内容",
        capabilityId: "content-ai-048",
        icon: FileImage,
      },
      {
        id: "products-pricing",
        label: "定价",
        capabilityId: "pricing-profit-059",
        icon: Calculator,
        activeCapabilityIds: ["pricing-profit-060"],
      },
      {
        id: "products-publication",
        label: "发布",
        capabilityId: "listing-online-products-061",
        icon: CloudUpload,
        activeCapabilityIds: ["listing-online-products-063"],
      },
    ],
  },
  {
    id: "operations",
    label: "运营",
    entries: [
      {
        id: "operations-stores",
        label: "店铺",
        capabilityId: "listing-online-products-053",
        icon: Store,
      },
      {
        id: "operations-online-products",
        label: "在线商品",
        capabilityId: "store-operations-067",
        icon: ShoppingBag,
        activeCapabilityIds: ["listing-online-products-062"],
      },
      {
        id: "operations-orders",
        label: "订单",
        capabilityId: "orders-after-sales-074",
        icon: ReceiptText,
      },
      {
        id: "operations-service",
        label: "客服",
        capabilityId: "orders-after-sales-085",
        icon: Headphones,
        activeCapabilityIds: ["orders-after-sales-081"],
      },
      {
        id: "operations-marketing",
        label: "营销",
        capabilityId: "store-operations-071",
        icon: Megaphone,
        activeCapabilityIds: ["store-operations-072"],
      },
    ],
  },
  {
    id: "fulfillment",
    label: "履约",
    entries: [
      {
        id: "fulfillment-suppliers",
        label: "供应商",
        capabilityId: "procurement-suppliers-094",
        icon: Building2,
      },
      {
        id: "fulfillment-procurement",
        label: "采购",
        capabilityId: "procurement-suppliers-090",
        icon: ShoppingCart,
      },
      {
        id: "fulfillment-inventory",
        label: "库存",
        capabilityId: "inventory-warehouse-100",
        icon: PackageCheck,
      },
      {
        id: "fulfillment-warehouses",
        label: "仓库",
        capabilityId: "inventory-warehouse-099",
        icon: Warehouse,
      },
      {
        id: "fulfillment-logistics",
        label: "物流",
        capabilityId: "logistics-fulfillment-107",
        icon: Truck,
      },
      {
        id: "fulfillment-workbench",
        label: "履约",
        capabilityId: "logistics-fulfillment-086",
        icon: ClipboardCheck,
      },
    ],
  },
  {
    id: "ai-workbench",
    label: "AI工作台",
    entries: [
      {
        id: "ai-automated-sourcing",
        label: "自动采集",
        capabilityId: "source-hub-021",
        icon: Bot,
      },
      {
        id: "ai-content-generation",
        label: "内容生成",
        capabilityId: "content-ai-042",
        icon: Languages,
      },
      {
        id: "ai-pricing",
        label: "定价",
        capabilityId: "pricing-profit-057",
        icon: BadgeDollarSign,
      },
      {
        id: "ai-publication",
        label: "刊登",
        capabilityId: "listing-online-products-064",
        icon: Upload,
      },
      {
        id: "ai-synchronization",
        label: "同步",
        capabilityId: "store-operations-068",
        icon: RefreshCw,
      },
      {
        id: "ai-exception-policies",
        label: "异常策略",
        capabilityId: "automation-center-121",
        icon: BellRing,
      },
    ],
  },
  {
    id: "data",
    label: "数据",
    entries: [
      {
        id: "data-analytics",
        label: "数据",
        capabilityId: "data-bi-124",
        icon: ChartNoAxesCombined,
      },
      {
        id: "data-finance",
        label: "财务",
        capabilityId: "finance-settlement-130",
        icon: CircleDollarSign,
      },
    ],
  },
] as const;

const DOMAIN_BY_CAPABILITY_ID = new Map(
  RESULT_SIDEBAR_NAVIGATION.flatMap((domain) =>
    domain.entries.flatMap((entry) =>
      [entry.capabilityId, ...(entry.activeCapabilityIds ?? [])].map(
        (capabilityId) => [capabilityId, domain.id] as const,
      ),
    ),
  ),
);

export function resultSidebarDomainForCapability(
  capabilityId: string,
): OperationalNavigationAreaId | undefined {
  return DOMAIN_BY_CAPABILITY_ID.get(capabilityId);
}

export function resolveResultSidebarEntries(
  groups: readonly ResolvedNavigationGroup[],
  domainId: OperationalNavigationAreaId,
): ResolvedResultSidebarEntry[] {
  const domain = RESULT_SIDEBAR_NAVIGATION.find(({ id }) => id === domainId);
  if (!domain) return [];

  const sourceItems = new Map(
    groups.flatMap(({ items }) => items.map((item) => [item.id, item] as const)),
  );

  return domain.entries.map((presentation) => {
    const source = sourceItems.get(presentation.capabilityId);
    if (!source) {
      throw new Error(`侧边栏入口 ${presentation.id} 缺少能力 ${presentation.capabilityId}`);
    }
    return {
      ...source,
      ...presentation,
      navigationAreaId: domain.id,
    };
  });
}
