import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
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
        <CapabilityStatusPage capabilityId="orders-after-sales-074" />
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: "订单中心" })).toBeInTheDocument();
    expect(screen.getAllByText("规划中")).toHaveLength(2);
    expect(screen.getByText("只读 · 当前无业务写入")).toBeInTheDocument();
    expect(screen.getByText("订单与客服")).toBeInTheDocument();
    expect(screen.getAllByText("订单与售后")).toHaveLength(2);
    expect(screen.getByText("销售订单")).toBeInTheDocument();
    for (const label of [
      "业务定位",
      "适用岗位",
      "业务对象",
      "功能上线后能够完成",
      "上游",
      "下游",
      "目标阶段",
      "当前已有底座",
      "尚未实现的能力",
    ]) {
      expect(screen.getByText(label)).toBeInTheDocument();
    }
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
    expect(screen.queryByText("规划中")).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });
});
