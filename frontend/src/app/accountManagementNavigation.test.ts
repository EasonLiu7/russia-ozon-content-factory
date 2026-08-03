import { describe, expect, it } from "vitest";

import { resolveAccountManagementSections } from "./accountManagementNavigation";

describe("resolveAccountManagementSections", () => {
  it("集中全部管理能力并复用租户路由", () => {
    const sections = resolveAccountManagementSections({
      capabilities: ["member:manage"],
      routePrefix: "/o/acme/w/global",
    });

    expect(sections.map(({ id, label }) => ({ id, label }))).toEqual([
      { id: "account", label: "当前账号" },
      { id: "organization", label: "组织与权限" },
      { id: "resources", label: "订阅与资源" },
      { id: "integrations", label: "集成与开放" },
      { id: "security", label: "安全、数据与支持" },
    ]);
    expect(sections.slice(1).flatMap(({ entries }) => entries)).toHaveLength(24);
    expect(
      sections
        .flatMap(({ entries }) => entries)
        .find(({ id }) => id === "system-ecosystem-142"),
    ).toMatchObject({
      label: "成员与邀请",
      route: "/o/acme/w/global/settings/organization",
      state: "PARTIAL",
      stateLabel: "部分可用",
    });
    expect(
      sections
        .flatMap(({ entries }) => entries)
        .find(({ id }) => id === "system-ecosystem-150"),
    ).toMatchObject({
      label: "账单与发票",
      route: "/o/acme/w/global/capabilities/system-ecosystem-150",
      state: "NOT_IMPLEMENTED",
      stateLabel: "规划中",
    });
    expect(
      sections.flatMap(({ entries }) => entries).find(({ id }) => id === "system-ecosystem-146"),
    ).toMatchObject({ state: "UNAVAILABLE", stateLabel: "无权限", route: undefined });

    expect(
      resolveAccountManagementSections({
        capabilities: ["audit:read"],
        routePrefix: "/o/acme/w/global",
      })
        .flatMap(({ entries }) => entries)
        .find(({ id }) => id === "system-ecosystem-146"),
    ).toMatchObject({ state: "CONTEXTUAL", stateLabel: "从实体进入", route: undefined });
  });

  it("不会把缺少能力的真实入口伪装为可操作链接", () => {
    const memberEntry = resolveAccountManagementSections({
      capabilities: [],
      routePrefix: "/o/acme/w/global",
    })
      .flatMap(({ entries }) => entries)
      .find(({ id }) => id === "system-ecosystem-142");

    expect(memberEntry).toMatchObject({
      route: undefined,
      state: "UNAVAILABLE",
      stateLabel: "无权限",
    });
  });

  it("个人账户规划项没有虚假路由或可操作状态", () => {
    const account = resolveAccountManagementSections({
      capabilities: [],
      routePrefix: "/o/acme/w/global",
    }).find(({ id }) => id === "account");

    expect(
      account?.entries.map(({ icon: _icon, ...entry }) => entry),
    ).toEqual([
      {
        id: "account-profile",
        label: "个人资料",
        state: "NOT_IMPLEMENTED",
        stateLabel: "规划中",
      },
      {
        id: "account-security",
        label: "账号安全",
        state: "NOT_IMPLEMENTED",
        stateLabel: "规划中",
      },
      {
        id: "account-notifications",
        label: "通知偏好",
        state: "NOT_IMPLEMENTED",
        stateLabel: "规划中",
      },
    ]);
  });
});
