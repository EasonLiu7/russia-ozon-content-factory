export const SHARED_ROUTE_CONTRACTS = {
  automation: {
    defaultViewId: "automation-center-118",
    routePath: "/automation/suggestions",
    viewIds: [
      "automation-center-114",
      "automation-center-118",
      "automation-center-121",
    ],
  },
  dashboard: {
    defaultViewId: "workbench-006",
    routePath: "/dashboard",
    viewIds: ["workbench-006", "workbench-007", "workbench-008"],
  },
  finance: {
    defaultViewId: "finance-settlement-130",
    routePath: "/finance",
    viewIds: [
      "finance-settlement-130",
      "finance-settlement-131",
      "finance-settlement-132",
    ],
  },
  insights: {
    defaultViewId: "orders-after-sales-081",
    routePath: "/insights",
    viewIds: [
      "store-operations-072",
      "store-operations-073",
      "orders-after-sales-081",
    ],
  },
  orders: {
    defaultViewId: "orders-after-sales-074",
    routePath: "/orders",
    viewIds: ["orders-after-sales-074", "orders-after-sales-083"],
  },
} as const;

export type SharedRouteKey = keyof typeof SHARED_ROUTE_CONTRACTS;

const ROUTE_PATH_BY_CAPABILITY_ID = new Map<string, string>(
  Object.values(SHARED_ROUTE_CONTRACTS).flatMap((contract) =>
    contract.viewIds.map((capabilityId) => [capabilityId, contract.routePath]),
  ),
);

export function sharedRoutePathForCapability(
  capabilityId: string,
): string | undefined {
  return ROUTE_PATH_BY_CAPABILITY_ID.get(capabilityId);
}
