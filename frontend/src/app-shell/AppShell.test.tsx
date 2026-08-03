import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router";
import { describe, expect, it, vi } from "vitest";

import { AppShell } from "@/app/AppShell";

function renderShell(route = "/workspace/imports", onLogout?: () => void) {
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
        capabilities={[
          "audit:read",
          "import:create",
          "member:manage",
          "product:read",
          "sku:configure",
        ]}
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
    expect(screen.getByRole("heading", { name: "市场与选品" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "内容与 AI" })).not.toBeInTheDocument();
  });

  it("shows container, domain, group and entry levels and switches them together", async () => {
    const user = userEvent.setup();
    renderShell();

    expect(screen.getByRole("heading", { name: "市场与选品" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "货源中心" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "商品中心" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "自有供应链" })).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "自有商品导入（部分可用）" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "内容与 AI" }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("link", { name: "AI工作台" }));

    expect(screen.getByRole("heading", { name: "内容与 AI" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "自动化中心" })).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "市场与选品" }),
    ).not.toBeInTheDocument();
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
    expect(screen.getByRole("heading", { name: "订单与售后" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "销售订单" })).toBeInTheDocument();
  });

  it("默认只折叠进阶工具，并在原业务分组直接保留规划入口", () => {
    renderShell();

    expect(screen.getByText(/进阶工具/).closest("details")).not.toHaveAttribute("open");
    expect(screen.queryByText("规划能力")).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "关键词 / 类目采集（规划中）" }),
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
