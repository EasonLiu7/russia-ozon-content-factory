import { describe, expect, it } from "vitest";

import {
  RESULT_SIDEBAR_NAVIGATION,
  resultSidebarDomainForCapability,
} from "./resultSidebarNavigation";

describe("官网结果域侧边栏真源", () => {
  it("严格只保留截图批准的 27 个业务入口", () => {
    expect(
      RESULT_SIDEBAR_NAVIGATION.map(({ label, entries }) => ({
        label,
        entries: entries.map((entry) => entry.label),
      })),
    ).toEqual([
      { label: "首页", entries: ["工作台"] },
      {
        label: "产品",
        entries: ["选品", "采集", "候选商品", "标准商品", "内容", "定价", "发布"],
      },
      {
        label: "运营",
        entries: ["店铺", "在线商品", "订单", "客服", "营销"],
      },
      {
        label: "履约",
        entries: ["供应商", "采购", "库存", "仓库", "物流", "履约"],
      },
      {
        label: "AI工作台",
        entries: ["自动采集", "内容生成", "定价", "刊登", "同步", "异常策略"],
      },
      { label: "数据", entries: ["数据", "财务"] },
    ]);

    const allEntries = RESULT_SIDEBAR_NAVIGATION.flatMap(({ entries }) => entries);
    expect(allEntries).toHaveLength(27);
    expect(allEntries.map(({ label }) => label)).not.toContain("商品中心");
    expect(allEntries.map(({ label }) => label)).not.toContain("货源中心");
  });

  it("每个入口都有唯一展示 ID、唯一图标和既有能力承载", () => {
    const entries = RESULT_SIDEBAR_NAVIGATION.flatMap(({ entries }) => entries);
    expect(new Set(entries.map(({ id }) => id)).size).toBe(entries.length);
    expect(new Set(entries.map(({ icon }) => icon)).size).toBe(entries.length);
    expect(entries.every(({ capabilityId }) => capabilityId.length > 0)).toBe(true);
  });

  it("运营入口绑定同名业务对象而不是相邻的部分实现页面", () => {
    const operations = RESULT_SIDEBAR_NAVIGATION.find(
      ({ id }) => id === "operations",
    );
    expect(
      Object.fromEntries(
        operations?.entries.map(({ capabilityId, label }) => [label, capabilityId]) ?? [],
      ),
    ).toEqual({
      店铺: "listing-online-products-053",
      在线商品: "store-operations-067",
      订单: "orders-after-sales-074",
      客服: "orders-after-sales-085",
      营销: "store-operations-071",
    });
  });

  it("把定价门禁与刊登校验深链归入产品域的定价和发布入口", () => {
    const products = RESULT_SIDEBAR_NAVIGATION.find(({ id }) => id === "products");
    const entries = Object.fromEntries(
      products?.entries.map((entry) => [entry.label, entry]) ?? [],
    );

    expect(entries["定价"].activeCapabilityIds).toContain("pricing-profit-060");
    expect(entries["发布"].activeCapabilityIds).toContain(
      "listing-online-products-063",
    );
    expect(resultSidebarDomainForCapability("pricing-profit-060")).toBe("products");
    expect(resultSidebarDomainForCapability("listing-online-products-063")).toBe(
      "products",
    );
  });
});
