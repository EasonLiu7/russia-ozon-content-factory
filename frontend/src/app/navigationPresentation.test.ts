import { describe, expect, it } from "vitest";

import { NAVIGATION_CAPABILITIES } from "./navigation";
import {
  ADVANCED_CAPABILITY_IDS,
  MANAGEMENT_CAPABILITY_IDS,
  NAVIGATION_AREAS,
  navigationAreaForCapability,
  navigationTierForCapability,
} from "./navigationPresentation";

describe("navigation presentation contract", () => {
  it("固定六个业务结果域及其非规划落地点", () => {
    expect(
      NAVIGATION_AREAS.map(({ id, label, landingCapabilityIds }) => ({
        id,
        label,
        landingCapabilityIds,
      })),
    ).toEqual([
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
      { id: "data", label: "数据", landingCapabilityIds: ["finance-settlement-130"] },
    ]);

    for (const area of NAVIGATION_AREAS) {
      expect(area.landingCapabilityIds).toHaveLength(1);
      const landing = NAVIGATION_CAPABILITIES.find(
        ({ id }) => id === area.landingCapabilityIds[0],
      );
      expect(landing?.route).toBeTruthy();
      expect(landing?.implementationStatus).not.toBe("NOT_IMPLEMENTED");
    }
  });

  it("把 164 个能力唯一分为 128 个主入口、12 个进阶工具和 24 个管理入口", () => {
    const catalogIds = NAVIGATION_CAPABILITIES.map(({ id }) => id);
    const mappedIds = catalogIds.filter(
      (id) => navigationAreaForCapability(id) !== undefined,
    );
    const counts = catalogIds.reduce<Record<string, number>>((result, id) => {
      const area = navigationAreaForCapability(id);
      if (area) result[area] = (result[area] ?? 0) + 1;
      return result;
    }, {});

    expect(mappedIds).toHaveLength(164);
    expect(new Set(mappedIds).size).toBe(164);
    expect(counts).toEqual({
      home: 10,
      products: 29,
      operations: 34,
      fulfillment: 28,
      "ai-workbench": 23,
      data: 16,
      management: 24,
    });
    expect(ADVANCED_CAPABILITY_IDS.size).toBe(12);
    expect(MANAGEMENT_CAPABILITY_IDS.size).toBe(24);
    expect(
      catalogIds.filter((id) => navigationTierForCapability(id) === "PRIMARY"),
    ).toHaveLength(128);
    expect(
      catalogIds.filter((id) => navigationTierForCapability(id) === "ADVANCED"),
    ).toHaveLength(12);
    expect(
      catalogIds.filter((id) => navigationTierForCapability(id) === "MANAGEMENT"),
    ).toHaveLength(24);
  });

  it("不把审批规则误移入管理中心", () => {
    expect(navigationAreaForCapability("system-ecosystem-145")).toBe("ai-workbench");
    expect(navigationTierForCapability("system-ecosystem-145")).toBe("PRIMARY");
    expect(navigationAreaForCapability("system-ecosystem-146")).toBe("management");
  });
});
