import type { CapabilityCatalogEntry } from "./capabilityCatalog";
import { sharedRoutePathForCapability } from "./sharedRouteContract";

export function officialWebsiteRouteSuffix(
  capability: Pick<CapabilityCatalogEntry, "id" | "route" | "status">,
): string | null {
  if (capability.status === "CONTEXTUAL" || !capability.route) return null;
  if (capability.id === "logistics-fulfillment-086") return "/fulfillment";

  const route = capability.route.replace(/^\/workspace/u, "");
  const sharedRoutePath = sharedRoutePathForCapability(capability.id);
  if (!sharedRoutePath) return route;
  if (sharedRoutePath !== route) {
    throw new Error(`共享入口 ${capability.id} 的路由合同与能力目录不一致`);
  }
  const separator = route.includes("?") ? "&" : "?";
  return `${route}${separator}view=${encodeURIComponent(capability.id)}`;
}
