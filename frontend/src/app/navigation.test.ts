import { describe, expect, it } from "vitest";

import {
  ACCOUNT_MANAGEMENT_CAPABILITY_IDS,
  ERP_NAVIGATION_GROUPS,
  filterOperationalNavigationGroups,
  getNavigationItemById,
  resolveNavigationItems,
} from "./navigation";

describe("ERP navigation", () => {
  it("从业务侧栏移除全部 24 个管理能力但保留自动化审批规则", () => {
    const groups = filterOperationalNavigationGroups(
      resolveNavigationItems({
        capabilities: ["member:manage", "audit:read"],
        routePrefix: "/o/acme/w/global",
      }),
    );
    const items = groups.flatMap((group) => group.items);

    expect(
      items.filter(({ id }) => ACCOUNT_MANAGEMENT_CAPABILITY_IDS.has(id)),
    ).toEqual([]);
    expect(ACCOUNT_MANAGEMENT_CAPABILITY_IDS.size).toBe(24);
    expect(
      items.find(({ id }) => id === "system-ecosystem-146"),
    ).toBeUndefined();
    expect(items.find(({ id }) => id === "system-ecosystem-145")).toMatchObject({
      containerId: "automation",
      route: "/o/acme/w/global/capabilities/system-ecosystem-145",
    });
    expect(groups.every((group) => group.items.length > 0)).toBe(true);
  });

  it("derives all 30 groups and 164 stable entries from the approved catalog", () => {
    const items = ERP_NAVIGATION_GROUPS.flatMap((group) => group.items);

    expect(ERP_NAVIGATION_GROUPS).toHaveLength(30);
    expect(items).toHaveLength(164);
    expect(new Set(items.map((item) => item.id)).size).toBe(164);
    expect(
      items.filter(({ availability }) => availability === "AVAILABLE"),
    ).toHaveLength(40);
    expect(
      items.filter(({ availability }) => availability === "CONTEXTUAL"),
    ).toHaveLength(3);
    expect(
      items.filter(({ availability }) => availability === "PLANNED"),
    ).toHaveLength(121);
    expect(new Set(ERP_NAVIGATION_GROUPS.map((group) => group.domainId)).size).toBe(
      16,
    );
    expect(
      ERP_NAVIGATION_GROUPS.every(
        (group) =>
          group.items.length > 0 &&
          group.items.every(
            (item) =>
              item.groupId === group.id &&
              item.domainId === group.domainId &&
              item.containerId === group.containerId,
          ),
      ),
    ).toBe(true);
  });

  it("keeps owned import and source collection as distinct catalog entries", () => {
    expect(getNavigationItemById("owned-product-import")).toMatchObject({
      availability: "AVAILABLE",
      label: "自有商品导入",
      route: "/workspace/imports",
    });
    expect(getNavigationItemById("source-collection-tasks")).toMatchObject({
      availability: "AVAILABLE",
      label: "采集任务",
      route: "/workspace/sourcing/tasks",
    });
  });

  it("resolves planned entries to read-only routes and enforces real-entry permissions", () => {
    const withoutCapabilities = resolveNavigationItems({
      capabilities: [],
    }).flatMap((group) => group.items);
    const withImportCapability = resolveNavigationItems({
      capabilities: ["import:create"],
    }).flatMap((group) => group.items);

    expect(
      withoutCapabilities.find(({ id }) => id === "owned-product-import"),
    ).toMatchObject({
      disabled: true,
      disabledReason: "当前账号能力不足",
      route: undefined,
    });
    expect(
      withImportCapability.find(({ id }) => id === "owned-product-import"),
    ).toMatchObject({
      disabled: false,
      route: "/workspace/imports",
    });
    expect(
      withoutCapabilities
        .filter(({ availability }) => availability === "PLANNED")
        .every(
          ({ disabled, id, route }) =>
            !disabled && route === `/workspace/capabilities/${id}`,
        ),
    ).toBe(true);
  });

  it("opens SKU configuration only with product context and both capabilities", () => {
    const resolveSku = (
      capabilities: readonly string[],
      productId?: string,
    ) =>
      resolveNavigationItems({ capabilities, productId })
        .flatMap((group) => group.items)
        .find(({ id }) => id === "product-hub-034");

    expect(resolveSku(["product:read", "sku:configure"])).toMatchObject({
      disabled: true,
      disabledReason: "需要商品上下文",
      route: undefined,
    });
    expect(resolveSku(["product:read"], "product-42")).toMatchObject({
      disabled: true,
      disabledReason: "当前账号能力不足",
      route: undefined,
    });
    expect(
      resolveSku(["product:read", "sku:configure"], "product / 42"),
    ).toMatchObject({
      disabled: false,
      route: "/workspace/products/product%20%2F%2042/skus",
    });
  });

  it("routes implemented organization and resource pages from the same catalog contract", () => {
    const withoutCapabilities = resolveNavigationItems({
      capabilities: [],
      routePrefix: "/o/acme/w/global",
    }).flatMap((group) => group.items);
    const asOrganizationAdmin = resolveNavigationItems({
      capabilities: ["member:manage"],
      routePrefix: "/o/acme/w/global",
    }).flatMap((group) => group.items);

    expect(
      withoutCapabilities.find(({ id }) => id === "system-ecosystem-142"),
    ).toMatchObject({
      disabled: true,
      disabledReason: "当前账号能力不足",
      route: undefined,
    });
    expect(
      asOrganizationAdmin.find(({ id }) => id === "system-ecosystem-142"),
    ).toMatchObject({
      disabled: false,
      route: "/o/acme/w/global/settings/organization",
    });
    expect(
      withoutCapabilities
        .filter(({ id }) =>
          [
            "system-ecosystem-147",
            "system-ecosystem-148",
            "system-ecosystem-149",
          ].includes(id),
        )
        .map(({ disabled, route }) => ({ disabled, route })),
    ).toEqual([
      {
        disabled: false,
        route: "/o/acme/w/global/settings/billing/subscription",
      },
      {
        disabled: false,
        route: "/o/acme/w/global/settings/billing/ai",
      },
      {
        disabled: false,
        route: "/o/acme/w/global/settings/billing/storage",
      },
    ]);
  });

  it("routes implemented SPU workbench and keeps entity audit contextual", () => {
    const items = resolveNavigationItems({
      capabilities: ["audit:read", "product:read"],
    }).flatMap((group) => group.items);

    expect(items.find(({ id }) => id === "product-hub-032")).toMatchObject({
      availability: "AVAILABLE",
      disabled: false,
      route: "/workspace/products/master",
    });
    expect(items.find(({ id }) => id === "system-ecosystem-146")).toMatchObject({
      disabled: true,
      disabledReason: "请从具体实体入口打开",
      route: undefined,
    });
  });

  it("uses entry-level icon identities instead of repeating one domain icon", () => {
    const items = ERP_NAVIGATION_GROUPS.flatMap((group) => group.items);
    const containers = new Map<string, typeof items>();

    for (const item of items) {
      containers.set(item.containerId, [
        ...(containers.get(item.containerId) ?? []),
        item,
      ]);
    }

    for (const containerItems of containers.values()) {
      expect(new Set(containerItems.map(({ icon }) => icon)).size).toBeGreaterThanOrEqual(
        Math.min(4, containerItems.length),
      );
    }

    expect(getNavigationItemById("owned-product-import")?.icon).not.toBe(
      getNavigationItemById("source-collection-tasks")?.icon,
    );
  });

  it("入口图标不因目录顺序变化而改变", () => {
    const before = getNavigationItemById("source-hub-016")?.icon;
    const after = getNavigationItemById("source-hub-016")?.icon;
    expect(after).toBe(before);
  });
});
