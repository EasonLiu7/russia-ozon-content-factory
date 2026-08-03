import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";

import type { AccountManagementSection } from "@/app/accountManagementNavigation";

import { AccountManagementPanel } from "./AccountManagementPanel";

const sections: readonly AccountManagementSection[] = [
  {
    id: "account",
    label: "当前账号",
    entries: [
      {
        id: "account-profile",
        label: "个人资料",
        state: "NOT_IMPLEMENTED",
        stateLabel: "规划中",
      },
    ],
  },
  {
    id: "organization",
    label: "当前组织",
    entries: [
      {
        id: "system-ecosystem-142",
        label: "成员与邀请",
        route: "/o/acme/w/global/settings/organization",
        state: "PARTIAL",
        stateLabel: "部分可用",
      },
      {
        id: "system-ecosystem-143",
        label: "角色与权限",
        state: "UNAVAILABLE",
        stateLabel: "无权限",
      },
    ],
  },
  {
    id: "resources",
    label: "订阅与资源",
    entries: [
      {
        id: "system-ecosystem-150",
        label: "账单与发票",
        route: "/o/acme/w/global/capabilities/system-ecosystem-150",
        state: "NOT_IMPLEMENTED",
        stateLabel: "规划中",
      },
    ],
  },
];

describe("AccountManagementPanel", () => {
  it("展示当前上下文、三个分组和文字状态", () => {
    render(
      <MemoryRouter>
        <AccountManagementPanel
          accountEmail="owner@example.com"
          businessSpaceName="俄罗斯 / Ozon"
          logoutPending={false}
          narrowViewport={false}
          onLogout={vi.fn()}
          onNavigate={vi.fn()}
          organizationName="光序内部组织"
          sections={sections}
        />
      </MemoryRouter>,
    );

    const panel = screen.getByRole("dialog", { name: "账户与组织管理" });
    expect(panel).toHaveAttribute("aria-modal", "false");
    expect(within(panel).getByText("owner@example.com")).toBeVisible();
    expect(within(panel).getByText("光序内部组织")).toBeVisible();
    expect(within(panel).getByText("俄罗斯 / Ozon")).toBeVisible();
    expect(
      within(panel).getByRole("heading", { name: "当前账号" }),
    ).toBeVisible();
    expect(
      within(panel).getByRole("heading", { name: "当前组织" }),
    ).toBeVisible();
    expect(
      within(panel).getByRole("heading", { name: "订阅与资源" }),
    ).toBeVisible();
    expect(within(panel).getAllByText("规划中")).toHaveLength(2);
    expect(within(panel).getByText("无权限")).toBeVisible();
    expect(
      within(panel).getByRole("button", { name: "角色与权限，无权限" }),
    ).toBeDisabled();
  });

  it("窄视口使用模态抽屉语义且真实链接会关闭面板", async () => {
    const user = userEvent.setup();
    const onNavigate = vi.fn();
    render(
      <MemoryRouter>
        <AccountManagementPanel
          accountEmail="owner@example.com"
          businessSpaceName="俄罗斯 / Ozon"
          logoutPending={false}
          narrowViewport
          onLogout={vi.fn()}
          onNavigate={onNavigate}
          organizationName="光序内部组织"
          sections={sections}
        />
      </MemoryRouter>,
    );

    const panel = screen.getByRole("dialog", { name: "账户与组织管理" });
    expect(panel).toHaveAttribute("aria-modal", "true");
    expect(panel).toHaveClass("gx-account-management--drawer");

    await user.click(
      within(panel).getByRole("link", { name: /成员与邀请/u }),
    );
    expect(onNavigate).toHaveBeenCalledOnce();
  });
});
