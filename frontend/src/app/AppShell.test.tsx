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

  it("首页侧栏只保留工作台，不再倾倒内部规划能力", async () => {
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

    expect(screen.getByRole("navigation", { name: "ERP 主导航" })).toBeVisible();
    expect(screen.getByRole("link", { name: "工作台（部分可用）" })).toHaveAttribute(
      "href",
      "/workspace/dashboard?view=workbench-006",
    );
    expect(screen.queryByText("规划功能")).not.toBeInTheDocument();
    expect(screen.queryByText("今日待办")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "折叠导航" }));
    expect(screen.getByRole("link", { name: "工作台（部分可用）" })).toHaveAttribute(
      "title",
      "工作台（部分可用）",
    );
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
    ).toHaveAttribute(
      "href",
      "/workspace/automation/suggestions?view=automation-center-121",
    );

    await user.click(
      within(topNavigation).getByRole("link", { name: "AI工作台" }),
    );
    expect(
      within(topNavigation).getByRole("link", { name: "AI工作台" }),
    ).toHaveAttribute("aria-current", "page");

    const sidebar = screen.getByRole("navigation", { name: "ERP 主导航" });
    expect(within(sidebar).getByText("自动采集")).toBeVisible();
    expect(within(sidebar).getByText("内容生成")).toBeVisible();
    expect(within(sidebar).getByText("异常策略")).toBeVisible();
    expect(within(sidebar).queryByText("规划功能")).not.toBeInTheDocument();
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

  it("专业深链仍恢复所属顶部域，但不把专业能力重新塞回侧栏", () => {
    renderWithAppProviders(
      <AppShell capabilities={["product:read", "content:edit"]}>
        <div>内容</div>
      </AppShell>,
      { route: "/workspace/products/product-42/facts" },
    );

    expect(
      screen.getByRole("link", { name: "AI工作台" }),
    ).toHaveAttribute("aria-current", "page");
    const sidebar = screen.getByRole("navigation", { name: "ERP 主导航" });
    expect(within(sidebar).queryByText("事实证据")).not.toBeInTheDocument();
    expect(sidebar.querySelectorAll('a[aria-current="page"]')).toHaveLength(0);
  });

  it("规划能力深链保持可访问，但首页侧栏仍只显示工作台", () => {
    renderWithAppProviders(
      <AppShell capabilities={[]}>
        <div>内容</div>
      </AppShell>,
      { route: "/workspace/capabilities/workbench-001" },
    );

    expect(screen.getByRole("link", { name: "首页" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    const sidebar = screen.getByRole("navigation", { name: "ERP 主导航" });
    expect(within(sidebar).getByText("工作台")).toBeVisible();
    expect(within(sidebar).queryByText("今日待办")).not.toBeInTheDocument();
  });

  it("管理路由切换为账户与组织管理侧栏而不残留业务侧栏", () => {
    renderWithAppProviders(
      <AppShell capabilities={["member:manage"]}>
        <div>内容</div>
      </AppShell>,
      { route: "/workspace/settings/organization" },
    );

    expect(
      screen.getByRole("navigation", { name: "账户与组织管理导航" }),
    ).toBeVisible();
    expect(screen.queryByRole("navigation", { name: "ERP 主导航" })).not.toBeInTheDocument();
    expect(screen.getByText("账户与组织管理", { selector: ".gx-sidebar__heading span" })).toBeVisible();
    expect(screen.getByRole("link", { name: /成员与邀请/u })).toHaveAttribute(
      "aria-current",
      "page",
    );
    for (const domain of ["首页", "产品", "运营", "履约", "AI工作台", "数据"]) {
      expect(screen.getByRole("link", { name: domain })).not.toHaveAttribute(
        "aria-current",
      );
    }
  });

  it("管理深链尾斜杠仍进入独立管理侧栏，折叠后入口保留可访问名称与提示", async () => {
    const user = userEvent.setup();
    renderWithAppProviders(
      <AppShell capabilities={["member:manage"]}>
        <div>内容</div>
      </AppShell>,
      { route: "/workspace/settings/organization/" },
    );

    expect(
      screen.getByRole("navigation", { name: "账户与组织管理导航" }),
    ).toBeVisible();
    await user.click(screen.getByRole("button", { name: "折叠导航" }));
    expect(screen.getByRole("link", { name: "成员与邀请（部分可用）" })).toHaveAttribute(
      "title",
      "成员与邀请（部分可用）",
    );
    expect(screen.getByRole("button", { name: "个人资料（规划中）" })).toHaveAttribute(
      "title",
      "个人资料（规划中）",
    );
  });

  it("共享页面按照 view 参数唯一高亮对应入口", () => {
    renderWithAppProviders(
      <AppShell capabilities={[]}>
        <div>内容</div>
      </AppShell>,
      { route: "/workspace/insights?view=store-operations-072" },
    );

    expect(screen.getByRole("link", { name: /营销/u })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: /客服/u })).not.toHaveAttribute(
      "aria-current",
    );
  });

  it.each([
    ["/workspace/dashboard", "工作台"],
    ["/workspace/insights", "客服"],
    ["/workspace/orders", "订单"],
    ["/workspace/finance", "财务"],
  ])("共享深链 %s 唯一高亮结果入口", (route, label) => {
    renderWithAppProviders(
      <AppShell capabilities={[]}>
        <div>内容</div>
      </AppShell>,
      { route },
    );

    const currentLinks = screen
      .getByRole("navigation", { name: "ERP 主导航" })
      .querySelectorAll('a[aria-current="page"]');
    expect(currentLinks).toHaveLength(1);
    expect(screen.getByRole("link", { name: new RegExp(`^${label}`, "u") })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("未进入 27 项的共享专业能力不伪造侧栏高亮", () => {
    renderWithAppProviders(
      <AppShell capabilities={[]}>
        <div>内容</div>
      </AppShell>,
      { route: "/workspace/automation/suggestions" },
    );

    expect(screen.getByRole("link", { name: "AI工作台" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(
      screen
        .getByRole("navigation", { name: "ERP 主导航" })
        .querySelectorAll('a[aria-current="page"]'),
    ).toHaveLength(0);
  });

  it("共享入口携带额外业务查询参数时仍唯一高亮 view 对应入口", () => {
    renderWithAppProviders(
      <AppShell capabilities={[]}>
        <div>内容</div>
      </AppShell>,
      {
        route:
          "/workspace/insights?storeId=store-1&view=store-operations-072",
      },
    );

    const currentLinks = screen
      .getByRole("navigation", { name: "ERP 主导航" })
      .querySelectorAll('a[aria-current="page"]');
    expect(currentLinks).toHaveLength(1);
    expect(screen.getByRole("link", { name: /营销/u })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("未进入 27 项的带尾斜杠专业深链不伪造结果入口高亮", () => {
    renderWithAppProviders(
      <AppShell capabilities={[]}>
        <div>内容</div>
      </AppShell>,
      { route: "/workspace/orders/?view=orders-after-sales-083" },
    );

    const currentLinks = screen
      .getByRole("navigation", { name: "ERP 主导航" })
      .querySelectorAll('a[aria-current="page"]');
    expect(currentLinks).toHaveLength(0);
    expect(screen.getByRole("link", { name: "运营" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("专业入口携带业务查询参数时仍保持唯一高亮", () => {
    renderWithAppProviders(
      <AppShell capabilities={["content:edit"]}>
        <div>内容</div>
      </AppShell>,
      { route: "/workspace/content/drafts?productId=product-42" },
    );

    expect(screen.getByRole("link", { name: /内容生成/u })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });
});
