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
    const businessSpace = screen.getByLabelText("当前业务空间");
    expect(businessSpace).toHaveTextContent("俄罗斯 / Ozon");
    expect(businessSpace).toHaveAttribute("aria-readonly", "true");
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
    expect(screen.getByRole("link", { name: "采集任务" })).toHaveAttribute(
      "href",
      "/workspace/imports",
    );
    expect(screen.getByRole("button", { name: /经营总览.*规划中/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /SKU 管理.*需要商品上下文/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /审计记录.*实体入口/ })).toBeDisabled();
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
});
