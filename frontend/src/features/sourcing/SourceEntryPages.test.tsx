import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SourceAdapterPage, SourceIntakePage, SourceTaskPage } from "./SourceIntakePage";
import * as api from "./api";

vi.mock("./api", async () => {
  const actual = await vi.importActual<typeof import("./api")>("./api");
  return { ...actual, listSourceIntakeTasks: vi.fn() };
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
  });

  it("把创建、任务和执行终端拆成三个业务语义不同的页面", async () => {
    const intake = renderPage(<SourceIntakePage />);
    expect(await screen.findByRole("heading", { name: "单个 / 多链接采集" })).toBeVisible();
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
});
