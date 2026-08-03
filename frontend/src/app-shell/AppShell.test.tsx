import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router";
import { describe, expect, it, vi } from "vitest";

import { AppShell } from "@/app/AppShell";

function renderShell(
  route = "/workspace/imports",
  onLogout?: () => void,
  capabilities: readonly string[] = [
    "audit:read",
    "import:create",
    "member:manage",
    "product:read",
    "sku:configure",
  ],
) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      addEventListener: vi.fn(),
      matches: false,
      removeEventListener: vi.fn(),
    })),
  );

  return render(
    <MemoryRouter initialEntries={[route]}>
      <AppShell
        capabilities={capabilities}
        onLogout={onLogout}
      >
        <h1>当前工作内容</h1>
        <LocationProbe />
      </AppShell>
    </MemoryRouter>,
  );
}

function LocationProbe() {
  const location = useLocation();
  return <output aria-label="当前路由">{location.pathname}</output>;
}

describe("final ERP AppShell", () => {
  it.each([
    ["/workspace/dashboard", "首页", ["工作台"]],
    [
      "/workspace/products/master",
      "产品",
      ["选品", "采集", "候选商品", "标准商品", "内容", "定价", "发布"],
    ],
    [
      "/workspace/platform/products",
      "运营",
      ["店铺", "在线商品", "订单", "客服", "营销"],
    ],
    [
      "/workspace/fulfillment",
      "履约",
      ["供应商", "采购", "库存", "仓库", "物流", "履约"],
    ],
    [
      "/workspace/sourcing/rules",
      "AI工作台",
      ["自动采集", "内容生成", "定价", "刊登", "同步", "异常策略"],
    ],
    ["/workspace/finance", "数据", ["数据", "财务"]],
  ])("只展示 %s 所属结果域的截图入口", (route, domain, expectedEntries) => {
    renderShell(route);

    expect(
      screen.getByText(domain, { selector: ".gx-sidebar__heading span" }),
    ).toBeVisible();
    const sidebar = screen.getByRole("navigation", { name: "ERP 主导航" });
    expect(
      Array.from(sidebar.querySelectorAll(".gx-nav-item__label")).map(
        (entry) => entry.textContent,
      ),
    ).toEqual(expectedEntries);
    expect(within(sidebar).queryByText("进阶工具")).not.toBeInTheDocument();
    expect(within(sidebar).queryByText("规划功能")).not.toBeInTheDocument();
    expect(within(sidebar).queryByText("商品中心")).not.toBeInTheDocument();
  });

  it("把品牌、六个业务结果域和账户管理放在独立头部区域", () => {
    renderShell();

    const banner = screen.getByRole("banner");
    expect(banner.querySelector(".gx-brand")).toHaveTextContent("光序 ERP");
    expect(
      screen.getByRole("navigation", { name: "ERP 顶部业务域" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("账号与全局操作")).toHaveTextContent(
      "owner@example.com",
    );
    const topNavigation = screen.getByRole("navigation", { name: "ERP 顶部业务域" });
    expect(within(topNavigation).getAllByRole("link").map((link) => link.textContent)).toEqual([
      "首页",
      "产品",
      "运营",
      "履约",
      "AI工作台",
      "数据",
    ]);
  });

  it("keeps unfinished global actions disabled and exposes a real read-only help route", () => {
    renderShell();

    expect(
      screen.getByRole("button", { name: "全局搜索（规划中）" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "通知（规划中）" }),
    ).toBeDisabled();
    expect(screen.getByRole("link", { name: "帮助与路线图" })).toHaveAttribute(
      "href",
      "/roadmap",
    );
  });

  it("使用可复制和可在新标签打开的页面链接切换业务域", () => {
    renderShell();

    const topNavigation = screen.getByRole("navigation", { name: "ERP 顶部业务域" });
    const activeLink = within(topNavigation).getByRole("link", { name: "产品" });
    expect(activeLink).toHaveAttribute("aria-current", "page");
    expect(activeLink).toHaveAttribute("href", "/workspace/products/master");
    expect(within(topNavigation).getByRole("link", { name: "运营" })).toHaveAttribute(
      "href",
      "/workspace/platform/products",
    );
  });

  it("Ctrl 点击新标签时不污染当前标签的业务域和侧栏", () => {
    renderShell();

    fireEvent.click(screen.getByRole("link", { name: "AI工作台" }), {
      button: 0,
      ctrlKey: true,
    });

    expect(screen.getByLabelText("当前路由")).toHaveTextContent("/workspace/imports");
    expect(screen.getByRole("link", { name: "产品" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    const sidebar = screen.getByRole("navigation", { name: "ERP 主导航" });
    expect(within(sidebar).getByRole("link", { name: /采集/u })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(
      Array.from(sidebar.querySelectorAll(".gx-nav-item__label")).map(
        (entry) => entry.textContent,
      ),
    ).toEqual(["选品", "采集", "候选商品", "标准商品", "内容", "定价", "发布"]);
  });

  it("切换顶部结果域时只切换截图批准的侧边栏入口", async () => {
    const user = userEvent.setup();
    renderShell();

    expect(screen.queryByText("商品中心")).not.toBeInTheDocument();
    expect(screen.queryByText("货源中心")).not.toBeInTheDocument();

    await user.click(screen.getByRole("link", { name: "AI工作台" }));

    const sidebar = screen.getByRole("navigation", { name: "ERP 主导航" });
    expect(
      Array.from(sidebar.querySelectorAll(".gx-nav-item__label")).map(
        (entry) => entry.textContent,
      ),
    ).toEqual(["自动采集", "内容生成", "定价", "刊登", "同步", "异常策略"]);
    expect(screen.getByLabelText("当前路由")).toHaveTextContent(
      "/workspace/automation/suggestions",
    );
  });

  it("从规划能力深链恢复对应业务域", () => {
    renderShell("/workspace/capabilities/orders-after-sales-074");

    expect(screen.getByRole("link", { name: "运营" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    const sidebar = screen.getByRole("navigation", { name: "ERP 主导航" });
    expect(within(sidebar).getByText("订单")).toBeVisible();
    expect(within(sidebar).queryByText("订单与售后")).not.toBeInTheDocument();
  });

  it("不再生成进阶和规划折叠区，但在结果入口直接显示上线状态", () => {
    renderShell("/workspace/platform/products");

    expect(screen.queryByText("进阶工具")).not.toBeInTheDocument();
    expect(screen.queryByText("规划功能")).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "店铺（规划中）" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("规划中").length).toBeGreaterThan(0);
  });

  it("shows immutable organization and business-space context", () => {
    renderShell();

    expect(screen.getByLabelText("组织上下文")).toHaveTextContent(
      "光序测试组织",
    );
    expect(screen.getByLabelText("业务空间上下文")).toHaveTextContent(
      "俄罗斯 / Ozon",
    );
    expect(screen.getByLabelText("平台上下文")).toHaveTextContent("Ozon");
    expect(screen.getByLabelText("更多平台（规划）")).toHaveAttribute(
      "aria-readonly",
      "true",
    );
  });

  it("opens the account menu and lets the current user log out", async () => {
    const user = userEvent.setup();
    const onLogout = vi.fn();
    renderShell("/workspace/imports", onLogout);

    await user.click(
      screen.getByRole("button", { name: "账户与组织管理" }),
    );
    await user.click(screen.getByRole("button", { name: "退出登录" }));

    expect(onLogout).toHaveBeenCalledOnce();
  });

  it("把组织和资源入口放入账号网关并从系统侧栏移除", async () => {
    const user = userEvent.setup();
    renderShell("/workspace/capabilities/system-ecosystem-140");

    await user.click(
      screen.getByRole("button", { name: "账户与组织管理" }),
    );
    const panel = screen.getByRole("dialog", { name: "账户与组织管理" });
    expect(within(panel).getByRole("link", { name: /组织资料/u })).toBeVisible();
    expect(within(panel).getByRole("link", { name: /软件订阅/u })).toBeVisible();
    expect(within(panel).getByRole("link", { name: /集成中心/u })).toBeVisible();
    expect(within(panel).getByRole("link", { name: /安全中心/u })).toBeVisible();

    expect(
      screen.queryByRole("navigation", { name: "ERP 主导航" }),
    ).not.toBeInTheDocument();
    const managementNavigation = screen.getByRole("navigation", {
      name: "账户与组织管理导航",
    });
    expect(
      within(managementNavigation).getByRole("link", { name: /组织资料/u }),
    ).toBeVisible();
    expect(
      within(managementNavigation).getByRole("link", { name: /软件订阅/u }),
    ).toBeVisible();
  });
});
