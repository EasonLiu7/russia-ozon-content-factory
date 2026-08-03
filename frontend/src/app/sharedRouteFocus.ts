import {
  SHARED_ROUTE_CONTRACTS,
  type SharedRouteKey,
} from "./sharedRouteContract";

export type { SharedRouteKey } from "./sharedRouteContract";

export function sharedRouteViewId(
  route: SharedRouteKey,
  searchParams: URLSearchParams,
): string {
  const requested = searchParams.get("view");
  const contract = SHARED_ROUTE_CONTRACTS[route];
  const allowedViewIds: readonly string[] = contract.viewIds;
  return requested && allowedViewIds.includes(requested)
    ? requested
    : contract.defaultViewId;
}
