import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SourceAdapterPage, SourceIntakePage, SourceTaskPage } from "./SourceIntakePage";
import { SourceLibraryPage } from "./SourceLibraryPage";
import * as api from "./api";
import * as merchandisingApi from "@/features/merchandising/api";

vi.mock("./api", async () => {
  const actual = await vi.importActual<typeof import("./api")>("./api");
  return { ...actual, listSourceIntakeTasks: vi.fn() };
});
vi.mock("@/features/merchandising/api", async () => {
  const actual = await vi.importActual<typeof import("@/features/merchandising/api")>("@/features/merchandising/api");
  return { ...actual, listIntakeCandidates: vi.fn() };
});

class ResizeObserverStub implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal("ResizeObserver", ResizeObserverStub);
Object.defineProperty(window, "matchMedia", {
  configurable: true,
  value: vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
});

function renderPage(page: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{page}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("货源采集入口", () => {
  beforeEach(() => {
    vi.mocked(api.listSourceIntakeTasks).mockResolvedValue({ tasks: [] });
    vi.mocked(merchandisingApi.listIntakeCandidates).mockResolvedValue({ items: [], total: 0 });
  });

  it("把创建、任务和执行终端拆成三个业务语义不同的页面", async () => {
    const intake = renderPage(<SourceIntakePage />);
    expect(await screen.findByRole("heading", { name: "单个 / 多链接采集" })).toBeVisible();
    expect(screen.getByText("产品 / 采集与货源")).toBeVisible();
    expect(screen.getByText("创建链接采集任务")).toBeVisible();
    intake.unmount();

    const tasks = renderPage(<SourceTaskPage />);
    expect(await screen.findByRole("heading", { name: "采集任务" })).toBeVisible();
    expect(screen.getByText("采集任务中心")).toBeVisible();
    expect(screen.queryByText("创建链接采集任务")).not.toBeInTheDocument();
    tasks.unmount();

    renderPage(<SourceAdapterPage />);
    expect(await screen.findByRole("heading", { name: "插件与来源链接导入" })).toBeVisible();
    expect(screen.getByText("执行终端交接状态")).toBeVisible();
    expect(screen.getByText("当前为部分实现")).toBeVisible();
  });

  it("货源商品库展示真实来源快照并引导进入标准商品", async () => {
    vi.mocked(merchandisingApi.listIntakeCandidates).mockResolvedValue({
      total: 1,
      items: [{
        source_product_id: "source-1",
        snapshot_id: "snapshot-1",
        supplier_product_id: "16880001",
        url: "https://detail.1688.com/offer/16880001.html",
        title: "真实货源商品",
        thumbnail_url: "https://img.example.test/16880001.webp",
        sku_count: 3,
        confirmed_at: "2026-07-31T00:00:00Z",
        claimed: false,
        claimed_master_product_id: null,
      }],
    });
    renderPage(<SourceLibraryPage />);
    expect(await screen.findByRole("heading", { name: "货源商品库" })).toBeVisible();
    expect(screen.getByText("产品 / 采集与货源")).toBeVisible();
    expect(await screen.findByText("真实货源商品")).toBeVisible();
    expect(screen.getByRole("img", { name: "真实货源商品商品图" })).toBeVisible();
    expect(screen.getByText("已确认不可变快照")).toBeVisible();
    const claimLink = screen.getByRole("link", { name: "认领并进入智能编辑" });
    expect(claimLink).toBeVisible();
    expect(claimLink).toHaveAttribute("href", "/products/intake?sourceProductId=source-1&snapshotId=snapshot-1&origin=link");
  });
});
