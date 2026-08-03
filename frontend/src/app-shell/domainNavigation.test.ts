import { describe, expect, it } from "vitest";

import { ERP_DOMAINS } from "@/app/capabilityCatalog";
import { ERP_NAVIGATION_GROUPS } from "@/app/navigation";

import {
  DOMAIN_NAVIGATION,
  capabilityIdForPath,
  domainLandingRoute,
  domainForPath,
  groupsForDomain,
} from "./domainNavigation";

describe("domain navigation", () => {
  it("固定六个业务结果域并使用互异图标", () => {
    expect(DOMAIN_NAVIGATION.map(({ label }) => label)).toEqual([
      "首页",
      "产品",
      "运营",
      "履约",
      "AI工作台",
      "数据",
    ]);
    expect(new Set(DOMAIN_NAVIGATION.map(({ icon }) => icon)).size).toBe(6);
  });

  it("六域覆盖全部运营组，同时保留 16 个业务领域", () => {
    const assignedIds = DOMAIN_NAVIGATION.flatMap(({ id }) =>
      groupsForDomain(id).flatMap(({ items }) => items.map((item) => item.id)),
    );

    expect(new Set(assignedIds).size).toBe(140);
    expect(assignedIds).toHaveLength(140);
    expect(ERP_NAVIGATION_GROUPS.flatMap(({ items }) => items)).toHaveLength(164);
    expect(new Set(ERP_DOMAINS.map(({ id }) => id)).size).toBe(16);
  });

  it.each([
    ["/workspace/imports", "products"],
    ["/o/acme/w/ru-ozon/imports", "products"],
    ["/workspace/content/review", "products"],
    ["/workspace/pricing/simulator", "products"],
    ["/workspace/publication/readiness", "products"],
    ["/workspace/sourcing/rules", "ai-workbench"],
    ["/workspace/content/drafts", "ai-workbench"],
    ["/workspace/products/product-42/skus", "products"],
    ["/workspace/products/product-42/facts", "ai-workbench"],
    ["/workspace/automation/suggestions?view=automation-center-114", "ai-workbench"],
    ["/workspace/insights?view=store-operations-072", "operations"],
    ["/workspace/capabilities/orders-after-sales-074", "operations"],
    ["/o/acme/w/global/capabilities/system-ecosystem-145", "ai-workbench"],
    ["/workspace/fulfillment", "fulfillment"],
    ["/workspace/fulfillment/", "fulfillment"],
  ])("resolves %s to %s after refresh", (path, domainId) => {
    expect(domainForPath(path)?.id).toBe(domainId);
    expect(groupsForDomain(domainId).length).toBeGreaterThan(0);
  });

  it.each([
    "/workspace/settings/organization",
    "/workspace/settings/billing",
    "/workspace/capabilities/system-ecosystem-142",
    "/workspace/capabilities/legacy-orders",
    "/unregistered",
  ])("does not highlight a business domain for %s", (path) => {
    expect(domainForPath(path)).toBeUndefined();
  });

  it("uses the actual AppRoutes capability owner for shared and contextual routes", () => {
    expect(capabilityIdForPath("/workspace/automation/suggestions")).toBe(
      "automation-center-118",
    );
    expect(capabilityIdForPath("/workspace/insights")).toBe(
      "orders-after-sales-081",
    );
    expect(
      capabilityIdForPath(
        "/workspace/insights?view=store-operations-072",
      ),
    ).toBe("store-operations-072");
    expect(
      capabilityIdForPath(
        "/workspace/orders?view=orders-after-sales-083",
      ),
    ).toBe("orders-after-sales-083");
    expect(
      capabilityIdForPath("/workspace/orders?view=content-ai-042"),
    ).toBe("orders-after-sales-074");
    expect(capabilityIdForPath("/workspace/products/product-42/facts")).toBe(
      "content-ai-041",
    );
    expect(capabilityIdForPath("/workspace/products/product-42/skus")).toBe(
      "product-hub-034",
    );
    expect(capabilityIdForPath("/workspace/dashboard/")).toBe("workbench-006");
    expect(capabilityIdForPath("/workspace/settings/organization/")).toBe(
      "system-ecosystem-142",
    );
  });

  it("returns a fixed primary landing route independent of account permissions", () => {
    expect(
      DOMAIN_NAVIGATION.map(({ id }) => [
        id,
        domainLandingRoute(id, "/o/acme/w/global"),
      ]),
    ).toEqual([
      ["home", "/o/acme/w/global/dashboard?view=workbench-006"],
      ["products", "/o/acme/w/global/products/master"],
      ["operations", "/o/acme/w/global/platform/products"],
      ["fulfillment", "/o/acme/w/global/fulfillment"],
      [
        "ai-workbench",
        "/o/acme/w/global/automation/suggestions?view=automation-center-121",
      ],
      ["data", "/o/acme/w/global/finance?view=finance-settlement-130"],
    ]);
    expect(domainLandingRoute("unknown", "/o/acme/w/global")).toBeUndefined();
  });
});
