import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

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

    const advanced = screen
      .getByText("展开进阶工具分层与入口边界")
      .closest("details");
    expect(advanced).not.toHaveAttribute("open");
    expect(
      Array.from(
        advanced?.querySelectorAll<HTMLElement>("[data-advanced-entry]") ?? [],
        (entry) => [
          entry.dataset.advancedDomain,
          entry.dataset.capabilityId,
          entry.textContent,
        ],
      ),
    ).toEqual([
      ["products", "source-hub-021", "智能条件采集"],
      ["products", "source-hub-024", "货源商品库"],
      ["products", "product-hub-035", "货源配对"],
      ["products", "product-hub-036", "类目与属性"],
      ["products", "product-hub-040", "商品质检与生命周期"],
      ["operations", "pricing-profit-059", "利润模拟"],
      ["operations", "pricing-profit-060", "价格与利润门禁"],
      ["operations", "listing-online-products-061", "刊登准备池"],
      ["operations", "listing-online-products-063", "刊登校验与 Dry-run"],
      ["ai-workbench", "content-ai-042", "多语言文案"],
      ["ai-workbench", "content-ai-044", "AI 图片工坊"],
      ["ai-workbench", "content-ai-048", "内容版本与审核"],
    ]);

    const management = screen.getByTestId("ops-management-entry-map");
    expect(
      management.querySelectorAll("[data-management-entry]"),
    ).toHaveLength(24);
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
      expect(within(management).getByText(entry)).toBeInTheDocument();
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
  });
});
