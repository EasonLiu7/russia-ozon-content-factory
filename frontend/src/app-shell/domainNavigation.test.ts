import { describe, expect, it } from "vitest";

import { ERP_NAVIGATION_GROUPS } from "@/app/navigation";

import {
  DOMAIN_NAVIGATION,
  domainForPath,
  groupsForDomain,
} from "./domainNavigation";

describe("domain navigation", () => {
  it("defines the seven approved ERP domains in order", () => {
    expect(DOMAIN_NAVIGATION.map(({ label }) => label)).toEqual([
      "运营总览",
      "商品增长",
      "平台销售",
      "供应链履约",
      "自动化中心",
      "数据经营",
      "系统治理",
    ]);
  });

  it("assigns every side-navigation group to exactly one top domain", () => {
    const assignedGroups = DOMAIN_NAVIGATION.flatMap(({ groups }) => groups);
    const uniqueGroups = new Set(assignedGroups);

    expect(uniqueGroups.size).toBe(assignedGroups.length);
    expect([...uniqueGroups].sort()).toEqual(
      ERP_NAVIGATION_GROUPS.map(({ id }) => id).sort(),
    );
  });

  it.each([
    ["/workspace/imports", "supply-chain-fulfillment"],
    ["/workspace/products/product-42/skus", "product-growth"],
    ["/workspace/capabilities/orders", "platform-sales"],
    ["/workspace/capabilities/settings", "system-governance"],
  ])("resolves %s to %s after refresh", (path, domainId) => {
    expect(domainForPath(path).id).toBe(domainId);
    expect(groupsForDomain(domainId).length).toBeGreaterThan(0);
  });
});
