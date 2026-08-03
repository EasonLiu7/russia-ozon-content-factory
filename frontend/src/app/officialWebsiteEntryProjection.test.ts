import { describe, expect, it } from "vitest";

import { CAPABILITY_CATALOG } from "./capabilityCatalog";
import rawNavigation from "./capabilityNavigation.data.json";
import { NAVIGATION_CAPABILITIES } from "./navigation";
import {
  OFFICIAL_WEBSITE_ENTRIES,
  officialWebsiteEntryById,
} from "./officialWebsiteEntryProjection";

describe("official website entry projection", () => {
  it("keeps the generated App runtime projection in lockstep with the catalog truth", () => {
    expect(NAVIGATION_CAPABILITIES).toEqual(rawNavigation.entries);

    const generatedNavigationById = new Map(
      rawNavigation.entries.map((entry) => [entry.id, entry]),
    );
    expect(generatedNavigationById.size).toBe(CAPABILITY_CATALOG.length);
    for (const capability of CAPABILITY_CATALOG) {
      expect(generatedNavigationById.get(capability.id)).toMatchObject({
        containerId: capability.containerId,
        containerLabel: capability.containerLabel,
        domainId: capability.domainId,
        domainLabel: capability.domainLabel,
        groupId: capability.groupId,
        groupLabel: capability.groupLabel,
        implementationStatus: capability.implementationStatus,
        label: capability.label,
        route: capability.route,
        status: capability.status,
      });
    }
  });

  it("projects every catalog capability into one official six-domain entry contract", () => {
    expect(OFFICIAL_WEBSITE_ENTRIES).toHaveLength(CAPABILITY_CATALOG.length);
    expect(new Set(OFFICIAL_WEBSITE_ENTRIES.map(({ capabilityId }) => capabilityId)).size)
      .toBe(CAPABILITY_CATALOG.length);
  });

  it("uses the current website domain, layer, route and honest status", () => {
    expect(officialWebsiteEntryById("market-selection-014")).toMatchObject({
      areaLabel: "产品",
      capabilityId: "market-selection-014",
      entryLayerLabel: "主入口",
      implementationStatusLabel: "部分实现",
      label: "选品项目与机会池",
      routeSuffix: "/selection/projects",
      workspacePathTemplate:
        "/o/:organizationSlug/w/:workspaceSlug/selection/projects",
    });
    expect(officialWebsiteEntryById("product-hub-035")).toMatchObject({
      areaLabel: "产品",
      entryLayerLabel: "进阶工具",
      implementationStatusLabel: "已实现",
      routeSuffix: "/products/sources",
    });
    expect(officialWebsiteEntryById("system-ecosystem-143")).toMatchObject({
      areaLabel: "账户与组织管理",
      entryLayerLabel: "账户与组织管理",
      implementationStatusLabel: "未实现",
    });
    expect(officialWebsiteEntryById("content-ai-048")).toMatchObject({
      areaLabel: "产品",
      routeSuffix: "/content/review",
    });
    expect(officialWebsiteEntryById("source-hub-021")).toMatchObject({
      areaLabel: "AI工作台",
      routeSuffix: "/sourcing/rules",
    });
    expect(officialWebsiteEntryById("pricing-profit-057")).toMatchObject({
      areaLabel: "AI工作台",
      availabilityLabel: "规划中",
    });
  });

  it("keeps planned capabilities discoverable without presenting them as usable", () => {
    expect(officialWebsiteEntryById("workbench-001")).toMatchObject({
      entryLayerLabel: "规划功能",
      availabilityLabel: "规划中",
      implementationStatusLabel: "未实现",
      routeSuffix: "/capabilities/workbench-001",
    });
  });

  it("assigns a stable view focus when several entries share one page", () => {
    expect(officialWebsiteEntryById("store-operations-072")?.routeSuffix).toBe(
      "/insights?view=store-operations-072",
    );
    expect(officialWebsiteEntryById("orders-after-sales-083")?.routeSuffix).toBe(
      "/orders?view=orders-after-sales-083",
    );
  });
});
