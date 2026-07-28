import { describe, expect, it } from "vitest";

import {
  ERP_NAVIGATION_GROUPS,
  getNavigationItemById,
  resolveNavigationItems,
} from "./navigation";

describe("ERP navigation", () => {
  it("derives all 30 groups and 164 stable entries from the approved catalog", () => {
    const items = ERP_NAVIGATION_GROUPS.flatMap((group) => group.items);

    expect(ERP_NAVIGATION_GROUPS).toHaveLength(30);
    expect(items).toHaveLength(164);
    expect(new Set(items.map((item) => item.id)).size).toBe(164);
    expect(
      items.filter(({ availability }) => availability === "AVAILABLE"),
    ).toHaveLength(1);
    expect(
      items.filter(({ availability }) => availability === "CONTEXTUAL"),
    ).toHaveLength(3);
    expect(
      items.filter(({ availability }) => availability === "PLANNED"),
    ).toHaveLength(160);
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
      availability: "PLANNED",
      label: "采集任务",
      route: "/workspace/capabilities/source-collection-tasks",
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

  it("keeps SPU and entity audit contextual entries out of global navigation", () => {
    const items = resolveNavigationItems({
      capabilities: ["audit:read", "product:read"],
    }).flatMap((group) => group.items);

    expect(items.find(({ id }) => id === "product-hub-032")).toMatchObject({
      disabled: true,
      disabledReason: "需要商品上下文",
      route: undefined,
    });
    expect(items.find(({ id }) => id === "system-ecosystem-146")).toMatchObject({
      disabled: true,
      disabledReason: "请从具体实体入口打开",
      route: undefined,
    });
  });
});
