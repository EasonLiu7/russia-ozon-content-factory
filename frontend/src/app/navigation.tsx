import {
  AlarmClock,
  BarChart3,
  BadgeDollarSign,
  BellRing,
  BookOpenCheck,
  Bot,
  Boxes,
  Building2,
  Calculator,
  CalendarClock,
  ChartNoAxesCombined,
  Circle,
  CircleDollarSign,
  ClipboardCheck,
  CloudUpload,
  FileImage,
  FileSearch,
  Gauge,
  Globe2,
  Headphones,
  Image,
  Languages,
  LayoutDashboard,
  ListChecks,
  Megaphone,
  PackageCheck,
  PackagePlus,
  PackageSearch,
  ReceiptText,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Store,
  Tags,
  Truck,
  Upload,
  UserRoundCog,
  Users,
  Warehouse,
  Workflow,
  Wrench,
  type LucideIcon,
} from "lucide-react";

import type {
  CapabilityImplementationStatus,
  CapabilityStatus,
} from "./capabilityCatalog";
import rawNavigation from "./capabilityNavigation.data.json";
import {
  MANAGEMENT_CAPABILITY_IDS,
  navigationAreaForCapability,
  navigationTierForCapability,
  type NavigationAreaId,
  type NavigationTier,
} from "./navigationPresentation";

type NavigationCatalogEntry = {
  id: string;
  containerId: string;
  containerLabel: string;
  domainId: string;
  domainLabel: string;
  groupId: string;
  groupLabel: string;
  label: string;
  status: CapabilityStatus;
  implementationStatus: CapabilityImplementationStatus;
  primaryBusinessObject: string;
  route: string | null;
  targetStage: string;
};

const NAVIGATION_CATALOG = rawNavigation.entries as NavigationCatalogEntry[];
export const NAVIGATION_CONTAINERS = rawNavigation.containers;
export const NAVIGATION_DOMAINS = rawNavigation.domains;
export const NAVIGATION_CAPABILITIES = NAVIGATION_CATALOG;

export type NavigationAvailability = CapabilityStatus;

export type NavigationItem = {
  id: string;
  containerId: string;
  containerLabel: string;
  domainId: string;
  domainLabel: string;
  groupId: string;
  groupLabel: string;
  label: string;
  icon: LucideIcon;
  availability: NavigationAvailability;
  implementationStatus: CapabilityImplementationStatus;
  route?: string;
  requiredCapabilities: readonly string[];
  futureStage: string;
  contextKind?: "PRODUCT" | "ENTITY";
  navigationAreaId: NavigationAreaId;
  navigationTier: NavigationTier;
};

export type NavigationGroup = {
  id: string;
  label: string;
  containerId: string;
  containerLabel: string;
  domainId: string;
  domainLabel: string;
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

export const ACCOUNT_MANAGEMENT_CAPABILITY_IDS = MANAGEMENT_CAPABILITY_IDS;

export const IMPORTS_ROUTE = "/workspace/imports";

const ENTRY_ICON_RULES: ReadonlyArray<{
  pattern: RegExp;
  icons: readonly LucideIcon[];
}> = [
  { pattern: /待办|任务/, icons: [ListChecks, ClipboardCheck, AlarmClock] },
  { pattern: /审批|审核/, icons: [BookOpenCheck, ClipboardCheck] },
  { pattern: /异常|告警|通知/, icons: [BellRing, Megaphone] },
  { pattern: /计划|日历|定时/, icons: [CalendarClock, AlarmClock] },
  { pattern: /采集|搜索|机会/, icons: [Search, FileSearch, PackageSearch] },
  { pattern: /导入|上传/, icons: [Upload, CloudUpload] },
  { pattern: /供应商|成员|客户/, icons: [Users, Building2, UserRoundCog] },
  { pattern: /商品|SPU/, icons: [Boxes, PackagePlus, PackageCheck] },
  { pattern: /SKU|属性|标签/, icons: [Tags, PackageCheck] },
  { pattern: /图片|素材|视觉/, icons: [Image, FileImage] },
  { pattern: /AI|智能|生成/, icons: [Sparkles, Bot] },
  { pattern: /翻译|多语|文案/, icons: [Languages, FileImage] },
  { pattern: /定价|利润|成本/, icons: [Calculator, BadgeDollarSign] },
  { pattern: /刊登|发布|在线/, icons: [CloudUpload, Globe2] },
  { pattern: /店铺/, icons: [Store, Building2] },
  { pattern: /订单/, icons: [ReceiptText, ShoppingBag] },
  { pattern: /客服|售后|退货/, icons: [Headphones, RefreshCw] },
  { pattern: /采购/, icons: [ShoppingBag, PackagePlus] },
  { pattern: /库存|仓库|仓储/, icons: [Warehouse, Boxes] },
  { pattern: /物流|履约|发货/, icons: [Truck, PackageCheck] },
  { pattern: /自动化|工作流|触发/, icons: [Workflow, Bot] },
  { pattern: /数据|分析|BI|报表/, icons: [ChartNoAxesCombined, BarChart3] },
  { pattern: /财务|结算|账单|费用/, icons: [CircleDollarSign, BadgeDollarSign] },
  { pattern: /安全|权限|审计/, icons: [ShieldCheck, UserRoundCog] },
  { pattern: /系统|设置|字典|配置/, icons: [Settings, Wrench] },
];

const FALLBACK_ENTRY_ICONS: readonly LucideIcon[] = [
  Gauge,
  LayoutDashboard,
  ListChecks,
  ClipboardCheck,
  AlarmClock,
  Search,
  FileSearch,
  PackageSearch,
  Upload,
  CloudUpload,
  Users,
  Building2,
  Boxes,
  PackagePlus,
  PackageCheck,
  Tags,
  Image,
  FileImage,
  Sparkles,
  Languages,
  Calculator,
  BadgeDollarSign,
  Globe2,
  Store,
  ReceiptText,
  Headphones,
  ShoppingBag,
  Warehouse,
  Truck,
  Workflow,
  Bot,
  ChartNoAxesCombined,
  BarChart3,
  CircleDollarSign,
  ShieldCheck,
  Settings,
  Wrench,
];

function iconForEntry(entry: NavigationCatalogEntry): LucideIcon {
  const semanticRule = ENTRY_ICON_RULES.find(({ pattern }) =>
    pattern.test(`${entry.label} ${entry.groupLabel}`),
  );
  const icons = semanticRule?.icons ?? FALLBACK_ENTRY_ICONS;
  const stableHash = [...entry.id].reduce(
    (hash, character) => (hash * 31 + character.charCodeAt(0)) >>> 0,
    0,
  );
  return icons[stableHash % icons.length] ?? Circle;
}

const NAVIGATION_ACCESS: Readonly<
  Record<
    string,
    {
      requiredCapabilities: readonly string[];
      contextKind?: "PRODUCT" | "ENTITY";
    }
  >
> = {
  "owned-product-import": {
    requiredCapabilities: ["import:create"],
  },
  "source-hub-016": {
    requiredCapabilities: ["import:create"],
  },
  "source-hub-020": {
    requiredCapabilities: ["import:create"],
  },
  "source-collection-tasks": {
    requiredCapabilities: ["import:create"],
  },
  "source-hub-017": {
    requiredCapabilities: ["import:create"],
  },
  "source-hub-021": {
    requiredCapabilities: ["import:create"],
  },
  "source-hub-022": {
    requiredCapabilities: ["import:create"],
  },
  "content-ai-042": {
    requiredCapabilities: ["content:edit"],
  },
  "content-ai-047": {
    requiredCapabilities: ["content:edit"],
  },
  "content-ai-048": {
    requiredCapabilities: ["content:edit"],
  },
  "content-ai-050": {
    requiredCapabilities: ["content:edit"],
  },
  "content-ai-051": {
    requiredCapabilities: ["content:edit"],
  },
  "product-hub-034": {
    requiredCapabilities: ["product:read", "sku:configure"],
    contextKind: "PRODUCT",
  },
  "content-ai-041": {
    requiredCapabilities: ["product:read", "content:edit"],
    contextKind: "PRODUCT",
  },
  "system-ecosystem-142": {
    requiredCapabilities: ["member:manage"],
  },
  "system-ecosystem-146": {
    requiredCapabilities: ["audit:read"],
    contextKind: "ENTITY",
  },
  "system-ecosystem-147": {
    requiredCapabilities: [],
  },
  "system-ecosystem-148": {
    requiredCapabilities: [],
  },
  "system-ecosystem-149": {
    requiredCapabilities: [],
  },
};

function catalogRoute(entry: NavigationCatalogEntry): string | undefined {
  if (entry.id === "logistics-fulfillment-086") {
    return "/workspace/fulfillment";
  }
  if (entry.status === "AVAILABLE" && entry.route) {
    return `/workspace${entry.route}`;
  }
  if (entry.status === "PLANNED") {
    return `/workspace/capabilities/${entry.id}`;
  }
  return undefined;
}

function toNavigationItem(entry: NavigationCatalogEntry): NavigationItem {
  const navigationAreaId = navigationAreaForCapability(entry.id);
  const navigationTier = navigationTierForCapability(entry.id);
  if (!navigationAreaId || !navigationTier) {
    throw new Error(`导航能力 ${entry.id} 缺少展示合同`);
  }
  const access = NAVIGATION_ACCESS[entry.id] ?? {
    requiredCapabilities: [],
  };
  return {
    id: entry.id,
    containerId: entry.containerId,
    containerLabel: entry.containerLabel,
    domainId: entry.domainId,
    domainLabel: entry.domainLabel,
    groupId: entry.groupId,
    groupLabel: entry.groupLabel,
    label: entry.label,
    icon: iconForEntry(entry),
    availability: entry.status,
    implementationStatus: entry.implementationStatus,
    route: catalogRoute(entry),
    requiredCapabilities: access.requiredCapabilities,
    futureStage: entry.targetStage,
    contextKind: access.contextKind,
    navigationAreaId,
    navigationTier,
  };
}

export const ERP_NAVIGATION_GROUPS: readonly NavigationGroup[] = [
  ...new Map(
    NAVIGATION_CATALOG.map((entry) => [
      entry.groupId,
      {
        id: entry.groupId,
        label: entry.groupLabel,
        containerId: entry.containerId,
        containerLabel: entry.containerLabel,
        domainId: entry.domainId,
        domainLabel: entry.domainLabel,
        items: NAVIGATION_CATALOG.filter(
          (candidate) => candidate.groupId === entry.groupId,
        ).map(toNavigationItem),
      },
    ]),
  ).values(),
];

export function getNavigationItemById(
  navigationItemId: string,
): NavigationItem | undefined {
  return ERP_NAVIGATION_GROUPS.flatMap((group) => group.items).find(
    (navigationItem) => navigationItem.id === navigationItemId,
  );
}

function hasRequiredCapabilities(
  item: NavigationItem,
  capabilities: readonly string[],
) {
  return item.requiredCapabilities.every((capability) =>
    capabilities.includes(capability),
  );
}

function withRoutePrefix(route: string, routePrefix: string) {
  return route.startsWith("/workspace")
    ? `${routePrefix}${route.slice("/workspace".length)}`
    : route;
}

export function resolveNavigationItems(
  context: NavigationContext,
): ResolvedNavigationGroup[] {
  const routePrefix = context.routePrefix ?? "/workspace";
  const capabilities = context.capabilities ?? [];

  return ERP_NAVIGATION_GROUPS.map((group) => ({
    ...group,
    items: group.items.map((item): ResolvedNavigationItem => {
      if (item.availability === "PLANNED") {
        return {
          ...item,
          disabled: false,
          route: `${routePrefix}/capabilities/${item.id}`,
        };
      }

      if (!hasRequiredCapabilities(item, capabilities)) {
        return {
          ...item,
          disabled: true,
          disabledReason: "当前账号能力不足",
          route: undefined,
        };
      }

      if (item.id === "product-hub-034") {
        if (!context.productId) {
          return {
            ...item,
            disabled: true,
            disabledReason: "需要商品上下文",
            route: undefined,
          };
        }
        return {
          ...item,
          disabled: false,
          route: `${routePrefix}/products/${encodeURIComponent(
            context.productId,
          )}/skus`,
        };
      }

      if (item.id === "content-ai-041") {
        if (!context.productId) {
          return {
            ...item,
            disabled: true,
            disabledReason: "需要商品上下文",
            route: undefined,
          };
        }
        return {
          ...item,
          disabled: false,
          route: `${routePrefix}/products/${encodeURIComponent(
            context.productId,
          )}/facts`,
        };
      }

      if (item.id === "system-ecosystem-146") {
        return {
          ...item,
          disabled: true,
          disabledReason: "请从具体实体入口打开",
          route: undefined,
        };
      }

      if (item.availability === "AVAILABLE" && item.route) {
        return {
          ...item,
          disabled: false,
          route: withRoutePrefix(item.route, routePrefix),
        };
      }

      return {
        ...item,
        disabled: true,
        disabledReason: "需要实体上下文",
        route: undefined,
      };
    }),
  }));
}

export function filterOperationalNavigationGroups(
  groups: readonly ResolvedNavigationGroup[],
): ResolvedNavigationGroup[] {
  return groups
    .map((group) => ({
      ...group,
      items: group.items.filter(
        ({ id }) =>
          !ACCOUNT_MANAGEMENT_CAPABILITY_IDS.has(id),
      ),
    }))
    .filter(({ items }) => items.length > 0);
}
