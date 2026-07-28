import {
  Activity,
  Boxes,
  Bot,
  Building2,
  ChartNoAxesCombined,
  CircleDollarSign,
  ClipboardList,
  FileClock,
  FileImage,
  FileText,
  Gauge,
  GitCompareArrows,
  Image,
  Languages,
  LayoutTemplate,
  ListChecks,
  Megaphone,
  PackageCheck,
  PackageSearch,
  Percent,
  Plug,
  ReceiptText,
  RefreshCw,
  ScanSearch,
  Settings,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Store,
  Tags,
  Timer,
  Truck,
  UserRoundCog,
  UsersRound,
  Video,
  Warehouse,
  Workflow,
  Wrench,
  WalletCards,
  type LucideIcon,
} from "lucide-react";

export type NavigationAvailability = "AVAILABLE" | "CONTEXTUAL" | "PLANNED";

export type NavigationItem = {
  id: string;
  groupId: string;
  label: string;
  icon: LucideIcon;
  availability: NavigationAvailability;
  route?: string;
  requiredCapabilities: readonly string[];
  businessSpaces?: readonly string[];
  futureStage?: string;
  contextKind?: "PRODUCT" | "ENTITY";
};

export type NavigationGroup = {
  id: string;
  label: string;
  items: readonly NavigationItem[];
};

export type NavigationContext = {
  capabilities?: readonly string[];
  productId?: string;
  routePrefix?: string;
};

export type ResolvedNavigationItem = NavigationItem & {
  disabled: boolean;
  disabledReason?: string;
};

export type ResolvedNavigationGroup = Omit<NavigationGroup, "items"> & {
  items: ResolvedNavigationItem[];
};

export const IMPORTS_ROUTE = "/workspace/imports";

type ItemOptions = Omit<
  NavigationItem,
  | "availability"
  | "groupId"
  | "icon"
  | "id"
  | "label"
  | "requiredCapabilities"
> & {
  availability?: NavigationAvailability;
  requiredCapabilities?: readonly string[];
};

function item(
  groupId: string,
  id: string,
  label: string,
  icon: LucideIcon,
  options: ItemOptions = {},
): NavigationItem {
  const { requiredCapabilities = [], ...optionalFields } = options;
  return {
    availability: "PLANNED",
    futureStage: "后续阶段",
    ...optionalFields,
    groupId,
    icon,
    id,
    label,
    requiredCapabilities,
  };
}

export const ERP_NAVIGATION_GROUPS: readonly NavigationGroup[] = [
  {
    id: "business-dashboard",
    label: "经营驾驶舱",
    items: [
      item("business-dashboard", "business-overview", "经营总览", Gauge),
      item("business-dashboard", "todos-and-errors", "待办与异常", ListChecks),
      item("business-dashboard", "platform-shop-overview", "平台与店铺概况", Store),
    ],
  },
  {
    id: "supply-chain",
    label: "供应链与采集",
    items: [
      item("supply-chain", "imports", "采集任务", ClipboardList, {
        availability: "AVAILABLE",
        requiredCapabilities: ["import:create"],
        route: IMPORTS_ROUTE,
      }),
      item("supply-chain", "source-products", "1688 商品库", PackageSearch),
      item("supply-chain", "suppliers", "供应商管理", UsersRound),
      item("supply-chain", "source-assets", "原始素材库", FileImage),
    ],
  },
  {
    id: "product-hub",
    label: "商品中台",
    items: [
      item("product-hub", "products", "商品中心", Boxes),
      item("product-hub", "product-skus", "SKU 管理", PackageCheck, {
        availability: "CONTEXTUAL",
        contextKind: "PRODUCT",
        requiredCapabilities: ["product:read", "sku:configure"],
      }),
      item("product-hub", "categories-and-attributes", "类目与属性", Tags),
      item("product-hub", "variant-mapping", "变体映射", GitCompareArrows),
      item("product-hub", "asset-mapping", "素材映射", ScanSearch),
    ],
  },
  {
    id: "smart-content",
    label: "智能内容",
    items: [
      item("smart-content", "fact-evidence", "事实证据", ShieldCheck),
      item("smart-content", "localized-copy", "多语言文案", Languages),
      item("smart-content", "ai-images", "AI 图片", Image),
      item("smart-content", "video-content", "视频内容", Video),
      item("smart-content", "content-layouts", "排版与内容模板", LayoutTemplate),
    ],
  },
  {
    id: "pricing-and-profit",
    label: "定价与利润",
    items: [
      item("pricing-and-profit", "cost-center", "成本中心", ReceiptText),
      item("pricing-and-profit", "pricing-rules", "定价规则", Percent),
      item("pricing-and-profit", "freight-tax-fx", "运费税费与汇率", Truck),
      item("pricing-and-profit", "profit-calculation", "利润测算", CircleDollarSign),
    ],
  },
  {
    id: "channels-and-listings",
    label: "渠道与刊登",
    items: [
      item("channels-and-listings", "platform-connections", "平台连接", Plug),
      item("channels-and-listings", "shops", "店铺管理", Store),
      item("channels-and-listings", "listing-center", "刊登中心", ShoppingBag),
      item("channels-and-listings", "bulk-listing", "批量上架", PackageCheck),
      item("channels-and-listings", "listing-sync", "商品同步与更新", RefreshCw),
    ],
  },
  {
    id: "shop-operations",
    label: "店铺运营",
    items: [
      item("shop-operations", "online-products", "在线商品", ShoppingBag),
      item("shop-operations", "orders", "订单中心", ReceiptText),
      item("shop-operations", "inventory", "库存协同", Warehouse),
      item("shop-operations", "campaigns", "营销活动", Megaphone),
      item("shop-operations", "after-sales", "售后与异常", Wrench),
    ],
  },
  {
    id: "automation",
    label: "自动化中心",
    items: [
      item("automation", "workflows", "自动化工作流", Workflow),
      item("automation", "scheduled-jobs", "定时任务", Timer),
      item("automation", "task-queue", "任务队列", Bot),
      item("automation", "exception-handling", "异常处理", Activity),
      item("automation", "execution-history", "执行记录", FileClock),
    ],
  },
  {
    id: "analytics",
    label: "数据中心",
    items: [
      item("analytics", "sales-analysis", "销售分析", ChartNoAxesCombined),
      item("analytics", "profit-analysis", "利润分析", CircleDollarSign),
      item("analytics", "product-performance", "商品表现", Sparkles),
      item("analytics", "platform-shop-comparison", "平台与店铺对比", GitCompareArrows),
    ],
  },
  {
    id: "system-governance",
    label: "系统与治理",
    items: [
      item("system-governance", "accounts-and-permissions", "组织账号与权限", UserRoundCog, {
        availability: "AVAILABLE",
        requiredCapabilities: ["member:manage"],
        route: "/workspace/settings/organization",
      }),
      item("system-governance", "billing-resources", "会员与资源", WalletCards, {
        availability: "AVAILABLE",
        route: "/workspace/settings/billing",
      }),
      item("system-governance", "integrations-and-credentials", "集成与凭据", Plug),
      item("system-governance", "audit-records", "审计记录", FileText, {
        availability: "CONTEXTUAL",
        contextKind: "ENTITY",
        requiredCapabilities: ["audit:read"],
      }),
      item("system-governance", "notifications", "通知与告警", Activity),
      item("system-governance", "settings", "系统设置", Settings),
    ],
  },
] as const;

export function getNavigationItemById(
  navigationItemId: string,
): NavigationItem | undefined {
  return ERP_NAVIGATION_GROUPS.flatMap((group) => group.items).find(
    (navigationItem) => navigationItem.id === navigationItemId,
  );
}

export function resolveNavigationItems(
  context: NavigationContext,
): ResolvedNavigationGroup[] {
  const routePrefix = context.routePrefix ?? "/workspace";
  return ERP_NAVIGATION_GROUPS.map((group) => ({
    ...group,
    items: group.items.map((navigationItem) => {
      if (navigationItem.availability === "PLANNED") {
        return {
          ...navigationItem,
          disabled: false,
          route: `${routePrefix}/capabilities/${navigationItem.id}`,
        };
      }

      if (
        navigationItem.requiredCapabilities.length > 0 &&
        !navigationItem.requiredCapabilities.every((capability) =>
          (context.capabilities ?? []).includes(capability),
        )
      ) {
        return {
          ...navigationItem,
          disabled: true,
          disabledReason: "当前账号能力不足",
          route: undefined,
        };
      }

      if (navigationItem.contextKind === "PRODUCT") {
        if (!context.productId) {
          return {
            ...navigationItem,
            disabled: true,
            disabledReason: "需要商品上下文",
            route: undefined,
          };
        }
        return {
          ...navigationItem,
          disabled: false,
          route: `${routePrefix}/products/${encodeURIComponent(context.productId)}/skus`,
        };
      }

      if (navigationItem.contextKind === "ENTITY") {
        return {
          ...navigationItem,
          disabled: true,
          disabledReason: "请从具体实体入口打开",
          route: undefined,
        };
      }

      return {
        ...navigationItem,
        disabled: false,
        route:
          navigationItem.route === IMPORTS_ROUTE
            ? `${routePrefix}/imports`
            : navigationItem.route === "/workspace/settings/organization"
              ? `${routePrefix}/settings/organization`
              : navigationItem.route === "/workspace/settings/billing"
                ? `${routePrefix}/settings/billing`
            : navigationItem.route,
      };
    }),
  }));
}
