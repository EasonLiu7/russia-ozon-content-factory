import {
  BarChart3,
  Bot,
  Boxes,
  Circle,
  CircleDollarSign,
  FileImage,
  Gauge,
  PackageSearch,
  ReceiptText,
  Settings,
  ShoppingBag,
  Store,
  Truck,
  Warehouse,
  type LucideIcon,
} from "lucide-react";

import {
  CAPABILITY_CATALOG,
  type CapabilityCatalogEntry,
  type CapabilityStatus,
} from "./capabilityCatalog";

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
  route?: string;
  requiredCapabilities: readonly string[];
  futureStage: string;
  contextKind?: "PRODUCT" | "ENTITY";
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

export const IMPORTS_ROUTE = "/workspace/imports";

const DOMAIN_ICONS: Readonly<Record<string, LucideIcon>> = {
  workbench: Gauge,
  "market-selection": PackageSearch,
  "source-hub": Truck,
  "product-hub": Boxes,
  "content-ai": FileImage,
  "pricing-profit": CircleDollarSign,
  "listing-online-products": ShoppingBag,
  "store-operations": Store,
  "orders-after-sales": ReceiptText,
  "procurement-suppliers": Truck,
  "inventory-warehouse": Warehouse,
  "logistics-fulfillment": Truck,
  "automation-center": Bot,
  "data-bi": BarChart3,
  "finance-settlement": CircleDollarSign,
  "system-ecosystem": Settings,
};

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
  "product-hub-034": {
    requiredCapabilities: ["product:read", "sku:configure"],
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

function catalogRoute(entry: CapabilityCatalogEntry): string | undefined {
  if (entry.status === "AVAILABLE" && entry.route) {
    return `/workspace${entry.route}`;
  }
  if (entry.status === "PLANNED") {
    return `/workspace/capabilities/${entry.id}`;
  }
  return undefined;
}

function toNavigationItem(entry: CapabilityCatalogEntry): NavigationItem {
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
    icon: DOMAIN_ICONS[entry.domainId] ?? Circle,
    availability: entry.status,
    route: catalogRoute(entry),
    requiredCapabilities: access.requiredCapabilities,
    futureStage: entry.targetStage,
    contextKind: access.contextKind,
  };
}

export const ERP_NAVIGATION_GROUPS: readonly NavigationGroup[] = [
  ...new Map(
    CAPABILITY_CATALOG.map((entry) => [
      entry.groupId,
      {
        id: entry.groupId,
        label: entry.groupLabel,
        containerId: entry.containerId,
        containerLabel: entry.containerLabel,
        domainId: entry.domainId,
        domainLabel: entry.domainLabel,
        items: CAPABILITY_CATALOG.filter(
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
