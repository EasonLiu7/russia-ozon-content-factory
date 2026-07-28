import { describe, expect, it } from "vitest";

import {
  ERP_NAVIGATION_GROUPS,
  resolveNavigationItems,
} from "./navigation";

const EXPECTED_GROUPS = [
  "经营驾驶舱",
  "供应链与采集",
  "商品中台",
  "智能内容",
  "定价与利润",
  "渠道与刊登",
  "店铺运营",
  "自动化中心",
  "数据中心",
  "系统与治理",
];

describe("ERP navigation", () => {
  it("keeps the approved ten-group capability map in order", () => {
    expect(ERP_NAVIGATION_GROUPS.map((group) => group.label)).toEqual(
      EXPECTED_GROUPS,
    );
    expect(ERP_NAVIGATION_GROUPS).toHaveLength(10);
  });

  it("exposes imports while leaving future capabilities disabled and unrouted", () => {
    const groups = resolveNavigationItems({
      capabilities: [
        "audit:read",
        "import:create",
        "product:read",
        "sku:configure",
      ],
    });
    const items = groups.flatMap((group) => group.items);
    const imports = items.find((item) => item.label === "采集任务");
    const audit = items.find((item) => item.label === "审计记录");
    const planned = items.filter((item) => item.availability === "PLANNED");
    const currentCapabilities = items
      .filter((item) => item.availability !== "PLANNED")
      .map((item) => item.label);

    expect(imports).toMatchObject({
      availability: "AVAILABLE",
      disabled: false,
      route: "/workspace/imports",
    });
    expect(audit).toMatchObject({
      availability: "CONTEXTUAL",
      disabled: true,
      route: undefined,
    });
    expect(audit?.disabledReason).toContain("实体");
    expect(currentCapabilities).toEqual([
      "采集任务",
      "SKU 管理",
      "组织账号与权限",
      "会员与资源",
      "审计记录",
    ]);
    expect(planned.length).toBeGreaterThan(0);
    expect(
      planned.every(
        (item) =>
          !item.disabled &&
          item.route === `/workspace/capabilities/${item.id}`,
      ),
    ).toBe(true);
  });

  it("opens SKU management only for an explicit product context", () => {
    const withoutProduct = resolveNavigationItems({
      capabilities: ["product:read", "sku:configure"],
    })
      .flatMap((group) => group.items)
      .find((item) => item.label === "SKU 管理");
    const withProduct = resolveNavigationItems({
      capabilities: ["product:read", "sku:configure"],
      productId: "product-42",
    })
      .flatMap((group) => group.items)
      .find((item) => item.label === "SKU 管理");

    expect(withoutProduct).toMatchObject({
      availability: "CONTEXTUAL",
      disabled: true,
      route: undefined,
    });
    expect(withoutProduct?.disabledReason).toContain("商品");
    expect(withProduct).toMatchObject({
      availability: "CONTEXTUAL",
      disabled: false,
      route: "/workspace/products/product-42/skus",
    });
  });

  it("removes direct routes when the authenticated account lacks required capabilities", () => {
    for (const context of [{}, { capabilities: [] }]) {
      const imports = resolveNavigationItems(context)
        .flatMap((group) => group.items)
        .find((item) => item.label === "采集任务");

      expect(imports).toMatchObject({
        disabled: true,
        disabledReason: "当前账号能力不足",
        route: undefined,
      });
    }
  });
});
