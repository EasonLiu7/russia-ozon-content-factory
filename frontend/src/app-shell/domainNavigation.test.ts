import { describe, expect, it } from "vitest";

import { ERP_DOMAINS } from "@/app/capabilityCatalog";
import { ERP_NAVIGATION_GROUPS } from "@/app/navigation";

import {
  DOMAIN_NAVIGATION,
  domainForPath,
  groupsForDomain,
} from "./domainNavigation";

describe("domain navigation", () => {
  it("derives the nine approved top containers in order", () => {
    expect(DOMAIN_NAVIGATION.map(({ label }) => label)).toEqual([
      "工作台",
      "选品与货源",
      "商品与内容",
      "刊登与店铺",
      "订单与客服",
      "采购与履约",
      "自动化",
      "数据与财务",
      "系统与生态",
    ]);
  });

  it("assigns every derived group and all 16 domains to one top container", () => {
    const assignedGroups = DOMAIN_NAVIGATION.flatMap(({ groups }) => groups);

    expect(new Set(assignedGroups).size).toBe(30);
    expect([...new Set(assignedGroups)].sort()).toEqual(
      ERP_NAVIGATION_GROUPS.map(({ id }) => id).sort(),
    );
    expect(new Set(ERP_DOMAINS.map(({ id }) => id)).size).toBe(16);
    expect(
      ERP_DOMAINS.every(({ containerId }) =>
        DOMAIN_NAVIGATION.some(({ id }) => id === containerId),
      ),
    ).toBe(true);
  });

  it.each([
    ["/workspace/imports", "sourcing"],
    ["/o/acme/w/ru-ozon/imports", "sourcing"],
    ["/workspace/products/product-42/skus", "product-content"],
    ["/workspace/automation/suggestions", "automation"],
    ["/workspace/capabilities/orders-after-sales-074", "orders-service"],
    ["/o/acme/w/global/capabilities/system-ecosystem-145", "automation"],
    ["/workspace/settings/organization", "system-ecosystem"],
    ["/workspace/settings/billing", "system-ecosystem"],
    ["/workspace/capabilities/legacy-orders", "workbench"],
    ["/unregistered", "workbench"],
  ])("resolves %s to %s after refresh", (path, domainId) => {
    expect(domainForPath(path).id).toBe(domainId);
    expect(groupsForDomain(domainId).length).toBeGreaterThan(0);
  });
});
