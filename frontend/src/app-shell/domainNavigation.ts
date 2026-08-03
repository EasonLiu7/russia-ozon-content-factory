import {
  BarChart3,
  Boxes,
  LayoutDashboard,
  Sparkles,
  Store,
  Truck,
  type LucideIcon,
} from "lucide-react";

import {
  ERP_NAVIGATION_GROUPS,
  NAVIGATION_CAPABILITIES,
  getNavigationItemById,
  type NavigationGroup,
} from "@/app/navigation";
import {
  NAVIGATION_AREAS,
  navigationAreaForCapability,
  type OperationalNavigationAreaId,
} from "@/app/navigationPresentation";
import { resultSidebarDomainForCapability } from "@/app/resultSidebarNavigation";

export type DomainNavigationStatus = "AVAILABLE" | "BETA" | "PLANNED";

export type DomainNavigationItem = {
  icon: LucideIcon;
  id: OperationalNavigationAreaId;
  label: string;
  landingCapabilityIds: readonly string[];
  requiredCapabilities: readonly string[];
  status: DomainNavigationStatus;
};

const AREA_ICONS: Readonly<Record<OperationalNavigationAreaId, LucideIcon>> = {
  home: LayoutDashboard,
  products: Boxes,
  operations: Store,
  fulfillment: Truck,
  "ai-workbench": Sparkles,
  data: BarChart3,
};

export const DOMAIN_NAVIGATION: readonly DomainNavigationItem[] =
  NAVIGATION_AREAS.map((area) => ({
    icon: AREA_ICONS[area.id],
    id: area.id,
    label: area.label,
    landingCapabilityIds: area.landingCapabilityIds,
    requiredCapabilities: [],
    status: "AVAILABLE",
  }));

export function groupsForDomain(domainId: string): NavigationGroup[] {
  return ERP_NAVIGATION_GROUPS.map((group) => ({
    ...group,
    items: group.items.filter(
      (item) => item.navigationAreaId === domainId,
    ),
  })).filter((group) => group.items.length > 0);
}

function findDomain(id: string | undefined): DomainNavigationItem | undefined {
  return DOMAIN_NAVIGATION.find((candidate) => candidate.id === id);
}

function domainForCapability(
  capabilityId: string,
): DomainNavigationItem | undefined {
  const areaId =
    resultSidebarDomainForCapability(capabilityId) ??
    navigationAreaForCapability(capabilityId);
  return areaId === "management" ? undefined : findDomain(areaId);
}

function normalizedWorkspacePath(pathname: string): string {
  const normalized = pathname.split(/[?#]/u, 1)[0]?.replace(
    /^\/o\/[^/]+\/w\/[^/]+/,
    "/workspace",
  ) ?? pathname;
  return normalized.length > 1 ? normalized.replace(/\/+$/u, "") : normalized;
}

function focusedCapabilityId(location: string): string | undefined {
  const query = location.split("?", 2)[1]?.split("#", 1)[0];
  if (!query) return undefined;
  const capabilityId = new URLSearchParams(query).get("view") ?? undefined;
  const item = capabilityId ? getNavigationItemById(capabilityId) : undefined;
  if (!item?.route) return undefined;
  const currentPath = normalizedWorkspacePath(location);
  const itemPath = normalizedWorkspacePath(item.route);
  return currentPath === itemPath ? capabilityId : undefined;
}

const EXACT_ROUTE_CAPABILITY_OWNERS: Readonly<Record<string, string>> = {
  "/workspace/dashboard": "workbench-006",
  "/workspace/automation/suggestions": "automation-center-118",
  "/workspace/orders": "orders-after-sales-074",
  "/workspace/fulfillment": "logistics-fulfillment-086",
  "/workspace/settings/billing": "system-ecosystem-147",
  "/workspace/finance": "finance-settlement-130",
  "/workspace/insights": "orders-after-sales-081",
};

const PARAMETERIZED_ROUTE_CAPABILITY_OWNERS: ReadonlyArray<{
  capabilityId: string;
  pattern: RegExp;
}> = [
  {
    capabilityId: "content-ai-041",
    pattern: /^\/workspace\/products\/[^/]+\/facts$/u,
  },
  {
    capabilityId: "product-hub-034",
    pattern: /^\/workspace\/products\/[^/]+\/skus$/u,
  },
];

export function capabilityIdForPath(pathname: string): string | undefined {
  const focusedId = focusedCapabilityId(pathname);
  if (focusedId) return focusedId;
  const workspacePath = normalizedWorkspacePath(pathname);

  const capabilityId =
    workspacePath.match(/^\/workspace\/capabilities\/([^/]+)$/)?.[1];
  if (capabilityId) {
    const item = getNavigationItemById(decodeURIComponent(capabilityId));
    return item?.id;
  }

  const parameterizedOwner = PARAMETERIZED_ROUTE_CAPABILITY_OWNERS.find(
    ({ pattern }) => pattern.test(workspacePath),
  );
  if (parameterizedOwner) return parameterizedOwner.capabilityId;

  const exactOwner = EXACT_ROUTE_CAPABILITY_OWNERS[workspacePath];
  if (exactOwner) return exactOwner;

  const routedCapabilities = NAVIGATION_CAPABILITIES.filter(
    (entry) =>
      entry.route !== null &&
      workspacePath === `/workspace${entry.route}`,
  );
  return routedCapabilities.length === 1 ? routedCapabilities[0]?.id : undefined;
}

export function domainForPath(
  pathname: string,
): DomainNavigationItem | undefined {
  const capabilityId = capabilityIdForPath(pathname);
  return capabilityId ? domainForCapability(capabilityId) : undefined;
}

function withRoutePrefix(route: string, routePrefix: string): string {
  return route.startsWith("/workspace")
    ? `${routePrefix}${route.slice("/workspace".length)}`
    : route;
}

export function domainLandingRoute(
  domainId: string,
  routePrefix = "/workspace",
): string | undefined {
  const domain = findDomain(domainId);
  const capabilityId = domain?.landingCapabilityIds[0];
  if (!capabilityId || domain?.landingCapabilityIds.length !== 1) {
    return undefined;
  }
  const landingItem = getNavigationItemById(capabilityId);
  if (!landingItem?.route) {
    return undefined;
  }
  return withRoutePrefix(landingItem.route, routePrefix);
}
