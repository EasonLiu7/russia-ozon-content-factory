export type OperationalNavigationAreaId =
  | "home"
  | "products"
  | "operations"
  | "fulfillment"
  | "ai-workbench"
  | "data";

export type NavigationAreaId = OperationalNavigationAreaId | "management";
export type NavigationTier = "PRIMARY" | "ADVANCED" | "MANAGEMENT";

export type NavigationArea = {
  id: OperationalNavigationAreaId;
  label: string;
  landingCapabilityIds: readonly string[];
};

export const NAVIGATION_AREAS: readonly NavigationArea[] = [
  { id: "home", label: "首页", landingCapabilityIds: ["workbench-006"] },
  {
    id: "products",
    label: "产品",
    landingCapabilityIds: ["product-hub-032"],
  },
  {
    id: "operations",
    label: "运营",
    landingCapabilityIds: ["listing-online-products-062"],
  },
  {
    id: "fulfillment",
    label: "履约",
    landingCapabilityIds: ["logistics-fulfillment-086"],
  },
  {
    id: "ai-workbench",
    label: "AI工作台",
    landingCapabilityIds: ["automation-center-121"],
  },
  {
    id: "data",
    label: "数据",
    landingCapabilityIds: ["finance-settlement-130"],
  },
] as const;

function numbered(prefix: string, start: number, end: number): string[] {
  return Array.from({ length: end - start + 1 }, (_, index) => {
    const number = String(start + index).padStart(3, "0");
    return `${prefix}-${number}`;
  });
}

export const NAVIGATION_AREA_CAPABILITY_IDS: Readonly<
  Record<NavigationAreaId, readonly string[]>
> = {
  home: numbered("workbench", 1, 10),
  products: [
    ...numbered("market-selection", 11, 15),
    ...numbered("source-hub", 16, 22),
    "source-collection-tasks",
    ...numbered("source-hub", 24, 26),
    "source-hub-028",
    "owned-product-import",
    ...numbered("source-hub", 30, 31),
    ...numbered("product-hub", 32, 40),
  ],
  operations: [
    ...numbered("listing-online-products", 52, 55),
    ...numbered("pricing-profit", 56, 60),
    ...numbered("listing-online-products", 61, 66),
    ...numbered("store-operations", 67, 73),
    ...numbered("orders-after-sales", 74, 85),
  ],
  fulfillment: [
    ...numbered("logistics-fulfillment", 86, 88),
    ...numbered("procurement-suppliers", 89, 98),
    ...numbered("inventory-warehouse", 99, 106),
    ...numbered("logistics-fulfillment", 107, 113),
  ],
  "ai-workbench": [
    "source-hub-027",
    ...numbered("content-ai", 41, 51),
    ...numbered("automation-center", 114, 123),
    "system-ecosystem-145",
  ],
  data: [
    ...numbered("data-bi", 124, 129),
    ...numbered("finance-settlement", 130, 135),
    ...numbered("data-bi", 136, 139),
  ],
  management: [
    ...numbered("system-ecosystem", 140, 144),
    ...numbered("system-ecosystem", 146, 164),
  ],
};

export const ADVANCED_CAPABILITY_IDS: ReadonlySet<string> = new Set([
  "source-hub-021",
  "source-hub-024",
  "product-hub-035",
  "product-hub-036",
  "product-hub-040",
  "content-ai-042",
  "content-ai-044",
  "content-ai-048",
  "pricing-profit-059",
  "pricing-profit-060",
  "listing-online-products-061",
  "listing-online-products-063",
]);

export const MANAGEMENT_CAPABILITY_IDS: ReadonlySet<string> = new Set(
  NAVIGATION_AREA_CAPABILITY_IDS.management,
);

const capabilityArea = new Map<string, NavigationAreaId>();
for (const [areaId, capabilityIds] of Object.entries(
  NAVIGATION_AREA_CAPABILITY_IDS,
) as Array<[NavigationAreaId, readonly string[]]>) {
  for (const capabilityId of capabilityIds) {
    if (capabilityArea.has(capabilityId)) {
      throw new Error(`导航能力 ${capabilityId} 被重复分配`);
    }
    capabilityArea.set(capabilityId, areaId);
  }
}

export function navigationAreaForCapability(
  capabilityId: string,
): NavigationAreaId | undefined {
  return capabilityArea.get(capabilityId);
}

export function navigationTierForCapability(
  capabilityId: string,
): NavigationTier | undefined {
  const areaId = navigationAreaForCapability(capabilityId);
  if (!areaId) return undefined;
  if (areaId === "management") return "MANAGEMENT";
  return ADVANCED_CAPABILITY_IDS.has(capabilityId) ? "ADVANCED" : "PRIMARY";
}
