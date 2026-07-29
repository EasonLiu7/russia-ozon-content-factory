import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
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
  it("keeps brand, nine catalog containers and account actions in separate header zones", () => {
    renderShell();

    const banner = screen.getByRole("banner");
    expect(banner.querySelector(".gx-brand")).toHaveTextContent("光序 ERP");
    expect(
      screen.getByRole("navigation", { name: "ERP 顶部容器" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("账号与全局操作")).toHaveTextContent(
      "owner@example.com",
    );
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual([
      "工作台",
      "选品与货源",
      "商品与内容",
      "刊登与店铺",
      "订单与客服",
      "采购与履约",
      "自动化",
      "数据与财务",
      "系统与生态",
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

  it("keeps one top-container tab stop and supports arrow-key activation", async () => {
    const user = userEvent.setup();
    renderShell();

    const tabs = screen.getAllByRole("tab");
    const activeTab = screen.getByRole("tab", { name: "选品与货源" });
    expect(tabs.filter((tab) => tab.tabIndex === 0)).toEqual([activeTab]);
    expect(
      tabs.filter((tab) => tab !== activeTab).every((tab) => tab.tabIndex === -1),
    ).toBe(true);

    activeTab.focus();
    await user.keyboard("{ArrowRight}");

    const nextTab = screen.getByRole("tab", { name: "商品与内容" });
    expect(nextTab).toHaveFocus();
    expect(nextTab).toHaveAttribute("aria-selected", "true");
  });

  it("shows container, domain, group and entry levels and switches them together", async () => {
    const user = userEvent.setup();
    renderShell();

    expect(screen.getByRole("heading", { name: "市场与选品" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "货源中心" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "自有供应链" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "自有商品导入" })).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "内容与 AI" }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "商品与内容" }));

    expect(screen.getByRole("heading", { name: "商品中心" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "内容与 AI" })).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "市场与选品" }),
    ).not.toBeInTheDocument();
    expect(screen.getByLabelText("当前路由")).toHaveTextContent(
      "/workspace/capabilities/source-hub-027",
    );
  });

  it("restores the active top container from a planned capability deep link", () => {
    renderShell("/workspace/capabilities/orders-after-sales-074");

    expect(screen.getByRole("tab", { name: "订单与客服" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByRole("heading", { name: "订单与售后" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "销售订单" })).toBeInTheDocument();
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

    const sidebar = screen.getByRole("navigation", { name: "ERP 主导航" });
    expect(within(sidebar).queryByText("组织资料")).not.toBeInTheDocument();
    expect(within(sidebar).queryByText("软件订阅")).not.toBeInTheDocument();
  });
});
