import {
  BarChart3,
  Bot,
  Boxes,
  Gauge,
  Settings,
  ShoppingBag,
  Truck,
  type LucideIcon,
} from "lucide-react";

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

export const DOMAIN_NAVIGATION: readonly DomainNavigationItem[] = [
  {
    groups: ["business-dashboard"],
    icon: Gauge,
    id: "operations-overview",
    label: "运营总览",
    requiredCapabilities: [],
    status: "PLANNED",
  },
  {
    groups: ["product-hub", "smart-content", "pricing-and-profit"],
    icon: Boxes,
    id: "product-growth",
    label: "商品增长",
    requiredCapabilities: [],
    status: "BETA",
  },
  {
    groups: ["channels-and-listings", "shop-operations"],
    icon: ShoppingBag,
    id: "platform-sales",
    label: "平台销售",
    requiredCapabilities: [],
    status: "PLANNED",
  },
  {
    groups: ["supply-chain"],
    icon: Truck,
    id: "supply-chain-fulfillment",
    label: "供应链履约",
    requiredCapabilities: [],
    status: "AVAILABLE",
  },
  {
    groups: ["automation"],
    icon: Bot,
    id: "automation-center",
    label: "自动化中心",
    requiredCapabilities: [],
    status: "PLANNED",
  },
  {
    groups: ["analytics"],
    icon: BarChart3,
    id: "data-operations",
    label: "数据经营",
    requiredCapabilities: [],
    status: "PLANNED",
  },
  {
    groups: ["system-governance"],
    icon: Settings,
    id: "system-governance",
    label: "系统治理",
    requiredCapabilities: [],
    status: "BETA",
  },
] as const;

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
  pathname = pathname.replace(/^\/o\/[^/]+\/w\/[^/]+/, "/workspace");
  if (pathname === "/workspace/imports") {
    return (
      DOMAIN_NAVIGATION.find(
        ({ id }) => id === "supply-chain-fulfillment",
      ) ?? FALLBACK_DOMAIN
    );
  }
  if (pathname.startsWith("/workspace/products/")) {
    return (
      DOMAIN_NAVIGATION.find(({ id }) => id === "product-growth") ??
      FALLBACK_DOMAIN
    );
  }
  const capabilityId =
    pathname.match(/^\/workspace\/capabilities\/([^/]+)$/)?.[1];
  if (capabilityId) {
    const groupId = getNavigationItemById(
      decodeURIComponent(capabilityId),
    )?.groupId;
    const matchedDomain = DOMAIN_NAVIGATION.find(({ groups }) =>
      groupId ? groups.includes(groupId) : false,
    );
    if (matchedDomain) {
      return matchedDomain;
    }
  }
  return FALLBACK_DOMAIN;
}
