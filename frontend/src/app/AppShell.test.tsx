import userEvent from "@testing-library/user-event";
import { act } from "@testing-library/react";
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
    expect(screen.getByRole("link", { name: "今日待办" })).toHaveAttribute(
      "href",
      "/workspace/capabilities/workbench-001",
    );
    expect(screen.getByRole("link", { name: "今日待办" })).toHaveAttribute(
      "title",
      "今日待办",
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

  it("在自动化侧栏保留审批规则且不常驻管理与实体审计入口", async () => {
    const user = userEvent.setup();
    renderWithAppProviders(
      <AppShell capabilities={["audit:read", "member:manage"]}>
        <div>内容</div>
      </AppShell>,
    );

    await user.click(screen.getByRole("tab", { name: "自动化" }));
    expect(screen.getByRole("link", { name: "审批规则" })).toBeVisible();

    await user.click(screen.getByRole("tab", { name: "系统与生态" }));
    expect(screen.queryByText("组织资料")).not.toBeInTheDocument();
    expect(screen.queryByText("实体审计记录")).not.toBeInTheDocument();
    expect(screen.queryByText("软件订阅")).not.toBeInTheDocument();
  });
});
