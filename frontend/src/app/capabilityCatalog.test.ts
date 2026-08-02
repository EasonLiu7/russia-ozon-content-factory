import { describe, expect, it } from "vitest";

import {
  CAPABILITY_CATALOG,
  ERP_CONTAINERS,
  ERP_DOMAINS,
  ERP_PRODUCT_MODEL,
  parseCapabilityCatalog,
} from "./capabilityCatalog";
import type { CapabilityCatalogEntry } from "./capabilityCatalog";

describe("光序 ERP 能力目录", () => {
  it("把审批规则归入自动化流程设计并保留实体审计的上下文边界", () => {
    const approval = CAPABILITY_CATALOG.find(
      ({ id }) => id === "system-ecosystem-145",
    );
    const entityAudit = CAPABILITY_CATALOG.find(
      ({ id }) => id === "system-ecosystem-146",
    );

    expect(approval).toMatchObject({
      containerId: "automation",
      containerLabel: "自动化",
      domainId: "automation-center",
      domainLabel: "自动化中心",
      groupId: "automation-center-01",
      groupLabel: "流程设计",
      label: "审批规则",
      status: "PLANNED",
    });
    expect(entityAudit).toMatchObject({
      containerId: "system-ecosystem",
      status: "CONTEXTUAL",
      route: null,
    });
  });

  it("定义九个 ID 唯一的界面容器", () => {
    expect(ERP_CONTAINERS).toHaveLength(9);
    expect(new Set(ERP_CONTAINERS.map((container) => container.id)).size).toBe(9);
  });

  it("定义十六个领域，且每个领域只归属一个容器", () => {
    expect(ERP_DOMAINS).toHaveLength(16);
    expect(new Set(ERP_DOMAINS.map((domain) => domain.id)).size).toBe(16);
    expect(
      ERP_DOMAINS.every((domain) =>
        ERP_CONTAINERS.some((container) => container.id === domain.containerId),
      ),
    ).toBe(true);
  });

  it("为每项能力提供唯一 ID 与完整的说明页元数据", () => {
    expect(new Set(CAPABILITY_CATALOG.map((capability) => capability.id)).size).toBe(
      CAPABILITY_CATALOG.length,
    );
    expect(CAPABILITY_CATALOG).toHaveLength(164);
    expect(CAPABILITY_CATALOG.map((capability) => capability.id)).toContain(
      "automation-center-119",
    );
    expect(
      CAPABILITY_CATALOG.every(
        (capability) =>
          capability.positioning.length > 0 &&
          capability.roles.length > 0 &&
          capability.businessObjects.length > 0 &&
          capability.futureCapabilities.length > 0 &&
          capability.targetStage.length > 0 &&
          capability.availableFoundation.length > 0 &&
          capability.missingCapabilities.length > 0 &&
          capability.primaryBusinessObject.length > 0 &&
          capability.pageStructure.length === 4 &&
          capability.completionCriteria.length >= 6 &&
          ["IMPLEMENTED", "PARTIAL", "NOT_IMPLEMENTED"].includes(
            capability.implementationStatus,
          ),
      ),
    ).toBe(true);
    expect(
      CAPABILITY_CATALOG.some((capability) =>
        /^终局能力 \d+$/.test(capability.label),
      ),
    ).toBe(false);
    expect(
      CAPABILITY_CATALOG.some(
        (capability) =>
          capability.roles.includes("对应业务岗位") ||
          capability.businessObjects.includes("对应业务对象"),
      ),
    ).toBe(false);
    expect(JSON.stringify(ERP_PRODUCT_MODEL)).not.toMatch(/\?{3,}/);
  });

  it("拒绝破坏过的目录数据而不是把它断言成可信类型", () => {
    const duplicateId = structuredClone(ERP_PRODUCT_MODEL) as unknown as { entries: CapabilityCatalogEntry[] };
    duplicateId.entries[1] = { ...duplicateId.entries[1], id: duplicateId.entries[0].id };
    expect(() => parseCapabilityCatalog(duplicateId)).toThrow(/ID/);

    const wrongContainer = structuredClone(ERP_PRODUCT_MODEL) as unknown as { entries: CapabilityCatalogEntry[] };
    wrongContainer.entries[0] = { ...wrongContainer.entries[0], containerId: "automation" };
    expect(() => parseCapabilityCatalog(wrongContainer)).toThrow(/容器/);

    const emptyMetadata = structuredClone(ERP_PRODUCT_MODEL) as unknown as { entries: CapabilityCatalogEntry[] };
    emptyMetadata.entries[0] = { ...emptyMetadata.entries[0], roles: [] };
    expect(() => parseCapabilityCatalog(emptyMetadata)).toThrow(/roles/);

    const placeholder = structuredClone(ERP_PRODUCT_MODEL) as unknown as { entries: CapabilityCatalogEntry[] };
    placeholder.entries[0] = { ...placeholder.entries[0], label: "终局能力 001" };
    expect(() => parseCapabilityCatalog(placeholder)).toThrow(/占位/);

    const wrongRoute = structuredClone(ERP_PRODUCT_MODEL) as unknown as { entries: CapabilityCatalogEntry[] };
    const importsIndex = wrongRoute.entries.findIndex(
      ({ id }) => id === "owned-product-import",
    );
    wrongRoute.entries[importsIndex] = {
      ...wrongRoute.entries[importsIndex],
      route: "/workspace/capabilities/not-imports",
    };
    expect(() => parseCapabilityCatalog(wrongRoute)).toThrow(/AVAILABLE/);

    const fakeImplemented = structuredClone(ERP_PRODUCT_MODEL) as unknown as { entries: CapabilityCatalogEntry[] };
    const plannedIndex = fakeImplemented.entries.findIndex(({ status }) => status === "PLANNED");
    fakeImplemented.entries[plannedIndex] = {
      ...fakeImplemented.entries[plannedIndex],
      implementationStatus: "IMPLEMENTED",
    };
    expect(() => parseCapabilityCatalog(fakeImplemented)).toThrow(/IMPLEMENTED/);
  });

  it("使状态和路由反映真实可达性", () => {
    const available = CAPABILITY_CATALOG.filter(
      (capability) => capability.status === "AVAILABLE",
    );
    const planned = CAPABILITY_CATALOG.filter(
      (capability) => capability.status === "PLANNED",
    );
    const contextual = CAPABILITY_CATALOG.filter(
      (capability) => capability.status === "CONTEXTUAL",
    );

    expect(available).toHaveLength(40);
    expect(contextual).toHaveLength(3);
    expect(planned).toHaveLength(121);
    expect(
      available.map(({ id, route }) => ({ id, route })),
    ).toEqual([
      { id: "workbench-006", route: "/dashboard" },
      { id: "workbench-007", route: "/dashboard" },
      { id: "workbench-008", route: "/dashboard" },
      { id: "market-selection-014", route: "/selection/projects" },
      { id: "source-hub-016", route: "/sourcing/intake" },
      { id: "source-hub-020", route: "/sourcing/adapter" },
      { id: "source-hub-021", route: "/sourcing/rules" },
      { id: "source-collection-tasks", route: "/sourcing/tasks" },
      { id: "source-hub-024", route: "/sourcing/library" },
      { id: "owned-product-import", route: "/imports" },
      { id: "product-hub-032", route: "/products/master" },
      { id: "product-hub-033", route: "/products/intake" },
      { id: "product-hub-035", route: "/products/sources" },
      { id: "product-hub-036", route: "/products/mappings" },
      { id: "product-hub-040", route: "/products/quality" },
      { id: "content-ai-042", route: "/content/drafts" },
      { id: "content-ai-044", route: "/content/images" },
      { id: "content-ai-048", route: "/content/review" },
      { id: "pricing-profit-059", route: "/pricing/simulator" },
      { id: "pricing-profit-060", route: "/pricing/gates" },
      {
        id: "listing-online-products-061",
        route: "/publication/readiness",
      },
      {
        id: "listing-online-products-062",
        route: "/platform/products",
      },
      {
        id: "listing-online-products-063",
        route: "/publication/dry-run",
      },
      {
        id: "store-operations-069",
        route: "/store/commerce",
      },
      {
        id: "store-operations-072",
        route: "/insights",
      },
      {
        id: "store-operations-073",
        route: "/insights",
      },
      {
        id: "orders-after-sales-074",
        route: "/orders",
      },
      {
        id: "orders-after-sales-081",
        route: "/insights",
      },
      {
        id: "orders-after-sales-083",
        route: "/orders",
      },
      {
        id: "logistics-fulfillment-086",
        route: "/orders",
      },
      {
        id: "automation-center-114",
        route: "/automation/suggestions",
      },
      {
        id: "automation-center-118",
        route: "/automation/suggestions",
      },
      {
        id: "automation-center-121",
        route: "/automation/suggestions",
      },
      {
        id: "finance-settlement-130",
        route: "/finance",
      },
      {
        id: "finance-settlement-131",
        route: "/finance",
      },
      {
        id: "finance-settlement-132",
        route: "/finance",
      },
      {
        id: "system-ecosystem-142",
        route: "/settings/organization",
      },
      {
        id: "system-ecosystem-147",
        route: "/settings/billing/subscription",
      },
      {
        id: "system-ecosystem-148",
        route: "/settings/billing/ai",
      },
      {
        id: "system-ecosystem-149",
        route: "/settings/billing/storage",
      },
    ]);
    expect(
      planned.every((capability) =>
        capability.route?.startsWith("/workspace/capabilities/") === true,
      ),
    ).toBe(true);
    expect(
      contextual.every(
        (capability) =>
          capability.route === null,
      ),
    ).toBe(true);
  });

  it("从完整产品模型派生岗位、履约、边界与全部纠偏", () => {
    expect(ERP_PRODUCT_MODEL.schemaVersion).toBe("2.0");
    expect(ERP_PRODUCT_MODEL.roles).toHaveLength(14);
    expect(ERP_PRODUCT_MODEL.businessFlow).toHaveLength(11);
    expect(ERP_PRODUCT_MODEL.fulfillmentModes).toHaveLength(3);
    expect(ERP_PRODUCT_MODEL.productBoundaries).toHaveLength(3);
    expect(ERP_PRODUCT_MODEL.corrections).toHaveLength(22);
    expect(
      ERP_PRODUCT_MODEL.corrections.map((correction) => correction.current),
    ).toEqual(
      expect.arrayContaining(["黑色整行反转表格", "采集任务指向 /imports", "资料导入", "系统治理", "通知与告警"]),
    );
  });

  it.each([
    ["roles", /roles/],
    ["businessFlow", /businessFlow/],
    ["fulfillmentModes", /fulfillmentModes/],
    ["productBoundaries", /productBoundaries/],
  ] as const)("删除批准基线的一个 %s 项时 fail closed", (field, expectedError) => {
    const damaged = structuredClone(ERP_PRODUCT_MODEL) as unknown as Record<
      string,
      unknown
    >;
    (damaged[field] as unknown[]).pop();

    expect(() => parseCapabilityCatalog(damaged)).toThrow(expectedError);
  });

  it("保存并校验三端隔离、内部默认拒绝和工单限权政策", () => {
    expect(ERP_PRODUCT_MODEL.boundaryPolicy).toEqual({
      crossSurfaceIsolation: "三端不得共享菜单、角色或默认数据访问",
      internalStaffDefaultAccess: "光序内部人员默认不可读取客户商品、订单、素材",
      supportAccess: "客户工单协助必须限人、限时、限数据范围",
    });

    for (const field of [
      "crossSurfaceIsolation",
      "internalStaffDefaultAccess",
      "supportAccess",
    ] as const) {
      const damaged = structuredClone(ERP_PRODUCT_MODEL) as unknown as {
        boundaryPolicy: Record<string, string>;
      };
      damaged.boundaryPolicy[field] = "";
      expect(() => parseCapabilityCatalog(damaged)).toThrow(/boundaryPolicy/);
    }
  });

  it("锁定三个已实现的实体上下文入口与两个执行终端的稳定消歧", () => {
    expect(
      CAPABILITY_CATALOG.filter((capability) => capability.status === "CONTEXTUAL").map(
        ({ id, label, route }) => ({ id, label, route }),
      ),
    ).toEqual([
      { id: "product-hub-034", label: "SKU 制作配置", route: null },
      { id: "content-ai-041", label: "事实证据", route: null },
      { id: "system-ecosystem-146", label: "实体审计记录", route: null },
    ]);
    expect(
      CAPABILITY_CATALOG.find(({ id }) => id === "product-hub-032"),
    ).toMatchObject({
      label: "商品工作台",
      status: "AVAILABLE",
      route: "/products/master",
    });
    const terminals = CAPABILITY_CATALOG.filter(({ label }) => label === "执行终端");
    expect(terminals).toHaveLength(2);
    expect(new Set(terminals.map(({ id }) => id)).size).toBe(2);
  });

  it("把路由可达性与真实实施状态分离并保守清除虚假完成", () => {
    const directlyReachable = CAPABILITY_CATALOG.filter(
      ({ status }) => status === "AVAILABLE",
    );
    const contextReachable = CAPABILITY_CATALOG.filter(
      ({ status }) => status === "CONTEXTUAL",
    );
    const unimplemented = CAPABILITY_CATALOG.filter(
      ({ implementationStatus }) => implementationStatus === "NOT_IMPLEMENTED",
    );

    expect(
      [...directlyReachable, ...contextReachable].every(
        ({ implementationStatus }) =>
          implementationStatus === "PARTIAL" ||
          implementationStatus === "IMPLEMENTED",
      ),
    ).toBe(true);
    expect(unimplemented).toHaveLength(121);
    expect(
      CAPABILITY_CATALOG.filter(
        ({ implementationStatus }) => implementationStatus === "IMPLEMENTED",
      ).map(({ id }) => id).sort(),
    ).toEqual([
      "content-ai-042",
      "content-ai-044",
      "listing-online-products-061",
      "listing-online-products-063",
      "pricing-profit-059",
      "pricing-profit-060",
      "product-hub-032",
      "product-hub-033",
      "product-hub-035",
      "product-hub-036",
      "product-hub-040",
    ]);
  });

  it("P1-S02 已实现能力必须从官网正式入口到达而不是继续显示规划中", () => {
    const expected = [
      ["product-hub-033", "/products/intake"],
      ["product-hub-035", "/products/sources"],
      ["product-hub-036", "/products/mappings"],
      ["product-hub-040", "/products/quality"],
      ["pricing-profit-059", "/pricing/simulator"],
      ["pricing-profit-060", "/pricing/gates"],
      ["listing-online-products-061", "/publication/readiness"],
      ["listing-online-products-063", "/publication/dry-run"],
    ] as const;

    for (const [id, route] of expected) {
      expect(CAPABILITY_CATALOG.find((entry) => entry.id === id)).toMatchObject({
        status: "AVAILABLE",
        route,
      });
    }
  });

  it("明确区分自有商品导入和已实现的采集任务", () => {
    const imports = CAPABILITY_CATALOG.find(
      (capability) => capability.label === "自有商品导入",
    );
    const collectionTasks = CAPABILITY_CATALOG.find(
      (capability) => capability.id === "source-collection-tasks",
    );

    expect(imports).toMatchObject({
      id: "owned-product-import",
      status: "AVAILABLE",
      route: "/imports",
    });
    expect(collectionTasks).toMatchObject({
      status: "AVAILABLE",
      route: "/sourcing/tasks",
    });
    expect(collectionTasks?.id).not.toBe(imports?.id);
    expect(collectionTasks?.route).not.toBe(imports?.route);
  });

  it("把来源素材与证据唯一归入商品与内容，而不是货源导航", () => {
    expect(
      CAPABILITY_CATALOG.find(({ label }) => label === "来源素材与证据"),
    ).toMatchObject({
      containerId: "product-content",
      domainId: "content-ai",
      groupId: "content-ai-02",
    });
  });
});
