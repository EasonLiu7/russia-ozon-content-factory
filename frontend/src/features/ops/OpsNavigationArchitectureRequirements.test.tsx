import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { OFFICIAL_WEBSITE_ENTRIES } from "../../app/officialWebsiteEntryProjection";
import { NAVIGATION_AREAS } from "../../app/navigationPresentation";
import { OpsNavigationArchitectureRequirements } from "./OpsNavigationArchitectureRequirements";

describe("OpsNavigationArchitectureRequirements", () => {
  it("shows the complete six-domain and management navigation contract", () => {
    render(<OpsNavigationArchitectureRequirements />);

    const domains = screen.getByTestId("ops-six-domain-map");
    for (const name of ["首页", "产品", "运营", "履约", "AI工作台", "数据"]) {
      expect(
        within(domains).getByRole("heading", { level: 3, name }),
      ).toBeInTheDocument();
    }
    expect(within(domains).getAllByText("典型任务")).toHaveLength(6);
    expect(within(domains).queryByText("二级功能入口")).not.toBeInTheDocument();

    for (const area of NAVIGATION_AREAS) {
      const group = domains.querySelector<HTMLElement>(
        `[data-primary-domain-group="${area.id}"]`,
      );
      expect(group).not.toBeNull();
      const expectedIds = OFFICIAL_WEBSITE_ENTRIES.filter(
        (entry) =>
          entry.areaId === area.id && entry.navigationTier === "PRIMARY",
      ).map((entry) => entry.capabilityId);
      expect(
        Array.from(
          group?.querySelectorAll<HTMLElement>("[data-primary-entry]") ?? [],
          (entry) => entry.dataset.capabilityId,
        ),
      ).toEqual(expectedIds);
      for (const id of expectedIds) {
        expect(within(group!).getByText(id)).toBeInTheDocument();
      }
      expect(within(group!).getAllByText(/主入口|规划功能/).length).toBeGreaterThan(0);
      expect(within(group!).getAllByText(/已实现|部分实现|未实现/).length).toBeGreaterThan(0);
    }

    const advanced = screen
      .getByText("展开进阶工具分层与入口边界")
      .closest("details");
    expect(advanced).not.toHaveAttribute("open");
    const advancedEntries = Array.from(
      advanced?.querySelectorAll<HTMLElement>("[data-advanced-entry]") ?? [],
    );
    expect(advancedEntries).toHaveLength(12);
    for (const entry of advancedEntries) {
      const id = entry.dataset.capabilityId;
      expect(id).toBeTruthy();
      expect(within(entry).getByText(id!)).toBeInTheDocument();
      expect(within(entry).getByText(/进阶工具/)).toBeInTheDocument();
      expect(within(entry).getByText(/已实现|部分实现|未实现/)).toBeInTheDocument();
    }

    const management = screen.getByTestId("ops-management-entry-map");
    expect(
      management.querySelectorAll("[data-management-entry]"),
    ).toHaveLength(24);
    for (const entry of management.querySelectorAll<HTMLElement>("[data-management-entry]")) {
      const id = entry.dataset.capabilityId;
      expect(id).toBeTruthy();
      expect(within(entry).getByText(id!)).toBeInTheDocument();
      expect(within(entry).getByText(/账户与组织管理/)).toBeInTheDocument();
      expect(within(entry).getByText(/已实现|部分实现|未实现/)).toBeInTheDocument();
    }
    for (const entry of [
      "组织资料",
      "业务空间",
      "成员与邀请",
      "角色与权限",
      "实体审计记录",
      "软件订阅",
      "账单与发票",
      "集成中心",
      "凭据保险箱",
      "Webhook",
      "安全中心",
      "数据治理",
      "支持工单与系统状态",
    ]) {
      expect(within(management).getByText(new RegExp(`${entry}$`))).toBeInTheDocument();
    }
    expect(within(management).queryByText("审批规则")).not.toBeInTheDocument();

    const migration = screen.getByTestId("ops-nine-to-six-mapping");
    expect(within(migration).getAllByRole("row")).toHaveLength(10);
    expect(within(migration).getByText("系统与生态")).toBeInTheDocument();
    expect(within(migration).getByText("移出业务六域")).toBeInTheDocument();

    expect(screen.getByText("目标权限模型不等于当前实现")).toBeInTheDocument();
    expect(screen.getByText(/当前后端仍使用六个固定组织角色/)).toBeInTheDocument();
    expect(screen.getByText(/六个业务域结构对所有账号保持固定/)).toBeInTheDocument();
    expect(screen.queryByText(/仅显示被授权的六域与管理入口/)).not.toBeInTheDocument();
    expect(screen.getByText(/规划入口继续可见/)).toBeInTheDocument();
    expect(screen.getByText(/页内吸顶锚点导航（滚动定位）/)).toBeInTheDocument();
    expect(screen.getByText(/权限以可自定义能力与数据范围为真源/)).toBeInTheDocument();
    expect(screen.getByText(/岗位名称只作为可编辑预设/)).toBeInTheDocument();
  });
});
