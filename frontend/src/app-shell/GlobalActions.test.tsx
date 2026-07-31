import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";

import type { AccountManagementSection } from "@/app/accountManagementNavigation";

import { GlobalActions } from "./GlobalActions";

const sections: readonly AccountManagementSection[] = [
  {
    id: "account",
    label: "当前账号",
    entries: [
      {
        id: "account-profile",
        label: "个人资料",
        state: "NOT_IMPLEMENTED",
        stateLabel: "未实现",
      },
    ],
  },
  {
    id: "organization",
    label: "当前组织",
    entries: [],
  },
  {
    id: "resources",
    label: "订阅与资源",
    entries: [],
  },
];

function renderActions(onLogout = vi.fn()) {
  return render(
    <MemoryRouter>
      <GlobalActions
        accountEmail="owner@example.com"
        businessSpaceName="俄罗斯 / Ozon"
        narrowViewport={false}
        onLogout={onLogout}
        organizationName="光序内部组织"
        sections={sections}
      />
    </MemoryRouter>,
  );
}

describe("GlobalActions", () => {
  it("支持 Escape 和外部点击关闭并把焦点还给触发器", async () => {
    const user = userEvent.setup();
    renderActions();
    const trigger = screen.getByRole("button", {
      name: "账户与组织管理",
    });

    await user.click(trigger);
    expect(
      screen.getByRole("dialog", { name: "账户与组织管理" }),
    ).toBeVisible();
    await user.keyboard("{Escape}");
    expect(
      screen.queryByRole("dialog", { name: "账户与组织管理" }),
    ).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();

    await user.click(trigger);
    await user.click(document.body);
    expect(
      screen.queryByRole("dialog", { name: "账户与组织管理" }),
    ).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("沿用真实退出行为并在完成后关闭面板", async () => {
    const user = userEvent.setup();
    const onLogout = vi.fn();
    renderActions(onLogout);

    await user.click(
      screen.getByRole("button", { name: "账户与组织管理" }),
    );
    await user.click(screen.getByRole("button", { name: "退出登录" }));

    expect(onLogout).toHaveBeenCalledOnce();
    expect(
      screen.queryByRole("dialog", { name: "账户与组织管理" }),
    ).not.toBeInTheDocument();
  });
});
