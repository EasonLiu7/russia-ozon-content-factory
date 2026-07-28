import { describe, expect, it } from "vitest";

import {
  CAPABILITY_CATALOG,
  ERP_CONTAINERS,
  ERP_DOMAINS,
  parseCapabilityCatalog,
} from "./capabilityCatalog";

describe("光序 ERP 能力目录", () => {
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
          capability.missingCapabilities.length > 0,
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
  });

  it("拒绝破坏过的目录数据而不是把它断言成可信类型", () => {
    const duplicateId = [...structuredClone(CAPABILITY_CATALOG)];
    duplicateId[1] = { ...duplicateId[1], id: duplicateId[0].id };
    expect(() => parseCapabilityCatalog(duplicateId)).toThrow(/ID/);

    const wrongContainer = [...structuredClone(CAPABILITY_CATALOG)];
    wrongContainer[0] = { ...wrongContainer[0], containerId: "automation" };
    expect(() => parseCapabilityCatalog(wrongContainer)).toThrow(/容器/);

    const emptyMetadata = [...structuredClone(CAPABILITY_CATALOG)];
    emptyMetadata[0] = { ...emptyMetadata[0], roles: [] };
    expect(() => parseCapabilityCatalog(emptyMetadata)).toThrow(/roles/);

    const placeholder = [...structuredClone(CAPABILITY_CATALOG)];
    placeholder[0] = { ...placeholder[0], label: "终局能力 001" };
    expect(() => parseCapabilityCatalog(placeholder)).toThrow(/占位/);

    const wrongRoute = [...structuredClone(CAPABILITY_CATALOG)];
    const importsIndex = wrongRoute.findIndex(
      ({ id }) => id === "owned-product-import",
    );
    wrongRoute[importsIndex] = {
      ...wrongRoute[importsIndex],
      route: "/workspace/capabilities/not-imports",
    };
    expect(() => parseCapabilityCatalog(wrongRoute)).toThrow(/AVAILABLE/);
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

    expect(available).toHaveLength(1);
    expect(available.every((capability) => capability.route === "/imports")).toBe(true);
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

  it("明确区分自有商品导入和规划中的采集任务", () => {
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
      status: "PLANNED",
      route: "/workspace/capabilities/source-collection-tasks",
    });
    expect(collectionTasks?.id).not.toBe(imports?.id);
    expect(collectionTasks?.route).not.toBe(imports?.route);
  });
});
