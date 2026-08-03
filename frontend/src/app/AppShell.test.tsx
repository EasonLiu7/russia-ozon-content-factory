import userEvent from "@testing-library/user-event";
import { act, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderWithAppProviders, screen } from "@/shared/test/render";

import { AppShell } from "./AppShell";

type ViewportChangeListener = (event: MediaQueryListEvent) => void;

function installNarrowViewport(initialMatches: boolean) {
  let matches = initialMatches;
  const listeners = new Set<ViewportChangeListener>();
  const mediaQueryList = {
    get matches() {
      return matches;
    },
    media: "(max-width: 900px)",
    onchange: null,
    addEventListener(type: string, listener: ViewportChangeListener) {
      if (type === "change") {
        listeners.add(listener);
      }
    },
    removeEventListener(type: string, listener: ViewportChangeListener) {
      if (type === "change") {
        listeners.delete(listener);
      }
    },
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  } as unknown as MediaQueryList;
  vi.stubGlobal("matchMedia", vi.fn(() => mediaQueryList));

  return {
    change(nextMatches: boolean) {
      matches = nextMatches;
      act(() => {
        const event = { matches } as MediaQueryListEvent;
        for (const listener of listeners) {
          listener(event);
        }
      });
    },
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AppShell", () => {
  it("separates the product brand from the read-only business space", () => {
    renderWithAppProviders(
      <AppShell
        capabilities={[
          "audit:read",
          "import:create",
          "product:read",
          "sku:configure",
        ]}
      >
        <h1>采集任务</h1>
      </AppShell>,
    );

    expect(screen.getByRole("banner")).toHaveTextContent("光序 ERP");
    const businessSpace = screen.getByLabelText("业务空间上下文");
    expect(businessSpace).toHaveTextContent("俄罗斯 / Ozon");
    expect(businessSpace).toHaveAttribute("aria-readonly", "true");
    expect(screen.getByLabelText("平台上下文")).toHaveTextContent("Ozon");
    expect(screen.getByLabelText("更多平台（规划）")).toHaveTextContent(
      "更多平台",
    );
    expect(screen.getByRole("heading", { name: "采集任务" })).toBeVisible();
  });

  it("retains accessible navigation names after visual collapse", async () => {
    const user = userEvent.setup();
    renderWithAppProviders(
      <AppShell
        capabilities={[
          "audit:read",
          "import:create",
          "product:read",
          "sku:configure",
        ]}
      >
        <div>内容</div>
      </AppShell>,
    );

    await user.click(screen.getByRole("button", { name: "折叠导航" }));

    expect(screen.getByRole("navigation", { name: "ERP 主导航" })).toBeVisible();
    expect(screen.getByRole("link", { name: "今日待办（规划中）" })).toHaveAttribute(
      "href",
      "/workspace/capabilities/workbench-001",
    );
    expect(screen.getByRole("link", { name: "今日待办（规划中）" })).toHaveAttribute(
      "title",
      "今日待办（规划中）",
    );
    expect(
      screen.queryByRole("link", { name: "自有商品导入" }),
    ).not.toBeInTheDocument();
  });

  it("starts narrow viewports collapsed and keeps the first toggle visual and semantic state aligned", async () => {
    installNarrowViewport(true);
    const user = userEvent.setup();
    const { container } = renderWithAppProviders(
      <AppShell capabilities={["import:create"]}>
        <div>内容</div>
      </AppShell>,
    );
    const shell = container.querySelector(".gx-app-shell");
    const toggle = screen.getByRole("button", { name: "展开导航" });

    expect(shell).toHaveClass("gx-app-shell--collapsed");
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    await user.click(toggle);

    expect(shell).not.toHaveClass("gx-app-shell--collapsed");
    expect(toggle).toHaveAccessibleName("折叠导航");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(toggle).toHaveFocus();
  });

  it("syncs real viewport changes without overwriting an explicit toggle in the same media state", async () => {
    const viewport = installNarrowViewport(true);
    const user = userEvent.setup();
    const { container } = renderWithAppProviders(
      <AppShell capabilities={["import:create"]}>
        <div>内容</div>
      </AppShell>,
    );
    const shell = container.querySelector(".gx-app-shell");

    viewport.change(false);

    const toggle = screen.getByRole("button", { name: "折叠导航" });
    expect(shell).not.toHaveClass("gx-app-shell--collapsed");
    expect(toggle).toHaveAttribute("aria-expanded", "true");

    await user.click(toggle);
    viewport.change(false);

    expect(shell).toHaveClass("gx-app-shell--collapsed");
    expect(toggle).toHaveAccessibleName("展开导航");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  it("固定六个顶部业务域并只从右上账户入口提供管理能力", async () => {
    const user = userEvent.setup();
    renderWithAppProviders(
      <AppShell capabilities={["audit:read", "member:manage"]}>
        <div>内容</div>
      </AppShell>,
      { route: "/workspace/dashboard" },
    );

    const topNavigation = screen.getByRole("navigation", {
      name: "ERP 顶部业务域",
    });
    expect(
      within(topNavigation)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["首页", "产品", "运营", "履约", "AI工作台", "数据"]);
    expect(within(topNavigation).getByRole("link", { name: "首页" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(
      within(topNavigation).getByRole("link", { name: "AI工作台" }),
    ).toHaveAttribute("href", "/workspace/automation/suggestions");

    await user.click(
      within(topNavigation).getByRole("link", { name: "AI工作台" }),
    );
    expect(
      within(topNavigation).getByRole("link", { name: "AI工作台" }),
    ).toHaveAttribute("aria-current", "page");

    const sidebar = screen.getByRole("navigation", { name: "ERP 主导航" });
    expect(within(sidebar).getByRole("link", { name: /审批规则/u })).toBeVisible();
    expect(within(sidebar).queryByText("组织资料")).not.toBeInTheDocument();
    expect(within(sidebar).queryByText("实体审计记录")).not.toBeInTheDocument();
    expect(within(sidebar).queryByText("软件订阅")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "账户与组织管理" }));
    const managementPanel = screen.getByRole("dialog", {
      name: "账户与组织管理",
    });
    expect(within(managementPanel).getByText("组织资料", { exact: true })).toBeVisible();
    expect(
      within(managementPanel).getByText("实体审计记录", { exact: true }),
    ).toBeVisible();
    expect(within(managementPanel).getByText("软件订阅", { exact: true })).toBeVisible();
  });

  it("事实证据深链同时恢复 AI 域、商品上下文和唯一高亮", () => {
    renderWithAppProviders(
      <AppShell capabilities={["product:read", "content:edit"]}>
        <div>内容</div>
      </AppShell>,
      { route: "/workspace/products/product-42/facts" },
    );

    expect(
      screen.getByRole("link", { name: "AI工作台" }),
    ).toHaveAttribute("aria-current", "page");
    expect(
      screen.getByRole("link", { name: /事实证据/u }),
    ).toHaveAttribute("aria-current", "page");
  });
});
