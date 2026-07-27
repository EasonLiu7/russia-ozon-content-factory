import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { renderWithAppProviders, screen } from "@/shared/test/render";

import { AppShell } from "./AppShell";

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
      "/imports",
    );
    expect(screen.getByRole("button", { name: /经营总览.*规划中/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /SKU 管理.*需要商品上下文/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /审计记录.*实体入口/ })).toBeDisabled();
  });
});
