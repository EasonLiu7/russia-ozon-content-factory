import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CapabilityStatusPage } from "./CapabilityStatusPage";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("CapabilityStatusPage", () => {
  it("renders every catalog fact for a planned capability without business writes", () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);

    render(
      <MemoryRouter>
        <CapabilityStatusPage capabilityId="orders-after-sales-075" />
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    expect(screen.getByText("未实现")).toBeInTheDocument();
    expect(screen.getByText(/当前只有产品定义，不具备业务能力/)).toBeInTheDocument();
    expect(screen.getByText("只读 · 当前无业务写入")).toBeInTheDocument();
    expect(screen.getByText("运营")).toBeInTheDocument();
    expect(screen.getByText("规划功能")).toBeInTheDocument();
    expect(screen.getAllByText("订单与售后")).toHaveLength(2);
    expect(screen.getByText("销售订单")).toBeInTheDocument();
    for (const label of [
      "业务定位",
      "推荐职责 / 可编辑角色模板",
      "核心业务对象",
      "全部业务对象",
      "页面必须具备的结构",
      "升级为“已实现”的完成标准",
      "功能上线后能够完成",
      "上游",
      "输出去向 / 业务对象",
      "自动化与人工接管边界",
      "目标阶段",
      "当前已有底座",
      "尚未实现的能力",
      "业务示例与帮助",
    ]) {
      expect(screen.getByText(label)).toBeInTheDocument();
    }
    expect(
      screen.getByText(/具体输出实体、字段和状态将在该能力进入实施规格时冻结/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/验证码、支付、生产批量写入、不可逆操作和例外处理必须由人工确认或接管/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "查看产品路线图与帮助" }),
    ).toHaveAttribute("href", "/roadmap");
    const status = screen.getByRole("status");
    expect(within(status).queryByRole("button")).not.toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each([
    ["not-registered"],
    ["owned-product-import"],
    ["product-hub-034"],
  ])("does not disguise %s as a planned capability page", (capabilityId) => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);

    render(
      <MemoryRouter>
        <CapabilityStatusPage capabilityId={capabilityId} />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", { name: "能力未登记或不可作为规划页" }),
    ).toBeInTheDocument();
    expect(screen.getByText("只读 · 当前无业务写入")).toBeInTheDocument();
    expect(screen.queryByText("未实现")).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });
});
