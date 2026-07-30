import {
  BarChart3,
  Bot,
  Boxes,
  Gauge,
  Settings,
  ShoppingBag,
  Store,
  Truck,
  type LucideIcon,
} from "lucide-react";

import {
  CAPABILITY_CATALOG,
  ERP_CONTAINERS,
} from "@/app/capabilityCatalog";
import {
  ERP_NAVIGATION_GROUPS,
  getNavigationItemById,
  type NavigationGroup,
} from "@/app/navigation";

export type DomainNavigationStatus = "AVAILABLE" | "BETA" | "PLANNED";

export type DomainNavigationItem = {
  groups: readonly string[];
  icon: LucideIcon;
  id: string;
  label: string;
  requiredCapabilities: readonly string[];
  status: DomainNavigationStatus;
};

const CONTAINER_ICONS: Readonly<Record<string, LucideIcon>> = {
  workbench: Gauge,
  sourcing: Truck,
  "product-content": Boxes,
  "listing-store": Store,
  "orders-service": ShoppingBag,
  "procurement-fulfillment": Truck,
  automation: Bot,
  "data-finance": BarChart3,
  "system-ecosystem": Settings,
};

export const DOMAIN_NAVIGATION: readonly DomainNavigationItem[] =
  ERP_CONTAINERS.map((container) => ({
    groups: ERP_NAVIGATION_GROUPS.filter(
      (group) => group.containerId === container.id,
    ).map((group) => group.id),
    icon: CONTAINER_ICONS[container.id] ?? Gauge,
    id: container.id,
    label: container.label,
    requiredCapabilities: [],
    status: "PLANNED",
  }));

const FALLBACK_DOMAIN = DOMAIN_NAVIGATION[0];

export function groupsForDomain(domainId: string): NavigationGroup[] {
  const domain =
    DOMAIN_NAVIGATION.find((candidate) => candidate.id === domainId) ??
    FALLBACK_DOMAIN;
  return domain.groups
    .map((groupId) =>
      ERP_NAVIGATION_GROUPS.find((group) => group.id === groupId),
    )
    .filter((group): group is NavigationGroup => group !== undefined);
}

export function domainForPath(pathname: string): DomainNavigationItem {
  const workspacePath = pathname.replace(
    /^\/o\/[^/]+\/w\/[^/]+/,
    "/workspace",
  );

  if (workspacePath === "/workspace/imports") {
    return findDomain("sourcing");
  }
  if (workspacePath.startsWith("/workspace/products/")) {
    return findDomain("product-content");
  }
  if (
    workspacePath === "/workspace/settings/organization" ||
    workspacePath.startsWith("/workspace/settings/billing")
  ) {
    return findDomain("system-ecosystem");
  }

  const routedCapability = CAPABILITY_CATALOG.find(
    (entry) =>
      entry.route !== undefined &&
      workspacePath === `/workspace${entry.route}`,
  );
  if (routedCapability) {
    return findDomain(routedCapability.containerId);
  }

  const capabilityId =
    workspacePath.match(/^\/workspace\/capabilities\/([^/]+)$/)?.[1];
  if (capabilityId) {
    const item = getNavigationItemById(decodeURIComponent(capabilityId));
    if (item) {
      return findDomain(item.containerId);
    }
  }

  return FALLBACK_DOMAIN;
}

function findDomain(id: string): DomainNavigationItem {
  return (
    DOMAIN_NAVIGATION.find((candidate) => candidate.id === id) ??
    FALLBACK_DOMAIN
  );
}
