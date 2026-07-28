import { render, screen } from "@testing-library/react";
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
  it("keeps brand, domain navigation and account actions in separate header zones", () => {
    renderShell();

    const banner = screen.getByRole("banner");
    expect(banner.querySelector(".gx-brand")).toHaveTextContent("光序 ERP");
    expect(
      screen.getByRole("navigation", { name: "ERP 业务领域" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("账号与全局操作")).toHaveTextContent(
      "owner@example.com",
    );
    expect(screen.getAllByRole("tab")).toHaveLength(7);
  });

  it("switches the linked sidebar groups when a top domain is selected", async () => {
    const user = userEvent.setup();
    renderShell();

    expect(screen.getByText("供应链与采集")).toBeInTheDocument();
    expect(screen.queryByText("智能内容")).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "商品增长" }));

    expect(screen.getByText("商品中台")).toBeInTheDocument();
    expect(screen.getByText("智能内容")).toBeInTheDocument();
    expect(screen.queryByText("供应链与采集")).not.toBeInTheDocument();
    expect(screen.getByLabelText("当前路由")).toHaveTextContent(
      "/workspace/capabilities/products",
    );
  });

  it("shows immutable organization and business-space context", () => {
    renderShell();

    expect(screen.getByLabelText("组织上下文")).toHaveTextContent(
      "光序测试组织",
    );
    expect(screen.getByLabelText("业务空间上下文")).toHaveTextContent(
      "俄罗斯 / Ozon",
    );
  });

  it("opens the account menu and lets the current user log out", async () => {
    const user = userEvent.setup();
    const onLogout = vi.fn();
    renderShell("/workspace/imports", onLogout);

    await user.click(screen.getByRole("button", { name: "账户菜单" }));
    await user.click(screen.getByRole("button", { name: "退出登录" }));

    expect(onLogout).toHaveBeenCalledOnce();
  });
});
