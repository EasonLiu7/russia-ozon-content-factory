import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { message } from "antd";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";

import * as api from "./api";
import { SelectionWorkbenchPage } from "./SelectionWorkbenchPage";

vi.mock("./api", async () => {
  const actual = await vi.importActual<typeof import("./api")>("./api");
  return {
    ...actual,
    listSelectionProjects: vi.fn(),
    createSelectionProject: vi.fn(),
    updateSelectionProject: vi.fn(),
    listSelectionRuns: vi.fn(),
    createSelectionRun: vi.fn(),
    listSelectionResults: vi.fn(),
    claimSelectionResult: vi.fn(),
  };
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

const project: api.SelectionProject = {
  id: "project-1",
  name: "俄罗斯收纳用品机会",
  target_market: "RU",
  target_platform: "OZON",
  presets: ["利润空间", "竞争强度"],
  conditions: { category: "收纳用品" },
  gates: { minimum_margin_rate: 0.2 },
  status: "ACTIVE",
  row_version: 1,
  created_at: "2026-08-03T00:00:00Z",
  updated_at: "2026-08-03T00:00:00Z",
};

const run: api.SelectionRun = {
  id: "run-1",
  project_id: "project-1",
  project_version: 1,
  status: "COMPLETED",
  coverage: {
    datasets: ["系统已确认的 1688 来源快照"],
    notes: ["不代表 1688 或 Ozon 全量市场"],
  },
  total_count: 1,
  recommended_count: 1,
  watch_count: 0,
  eliminated_count: 0,
  external_write: false,
  created_at: "2026-08-03T00:00:00Z",
  completed_at: "2026-08-03T00:00:01Z",
};

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}{location.search}</output>;
}

beforeEach(() => {
  vi.spyOn(message, "success").mockImplementation(() => undefined as never);
  vi.mocked(api.listSelectionProjects).mockResolvedValue({ items: [project], total: 1 });
  vi.mocked(api.listSelectionRuns).mockResolvedValue({ items: [run], total: 1 });
  vi.mocked(api.listSelectionResults).mockResolvedValue({
    items: [{
      id: "result-1",
      run_id: "run-1",
      source_kind: "1688_CAPTURE_SNAPSHOT",
      source_product_id: "source-1",
      snapshot_id: "snapshot-1",
      title: "1688 大容量旅行收纳袋",
      thumbnail_url: "https://example.test/source.jpg",
      supplier_name: "义乌收纳用品厂",
      purchase_price: "18.50",
      score: 86,
      classification: "RECOMMENDED",
      evidence: { sku_count: 4, data_source: "确认快照" },
      retention_until: "2026-08-10T00:00:00Z",
      candidate_id: "candidate-1",
      claimed_master_product_id: null,
      row_version: 1,
    }],
    total: 1,
  });
  vi.mocked(api.claimSelectionResult).mockResolvedValue({
    result: {
      id: "result-1", run_id: "run-1", source_kind: "1688_CAPTURE_SNAPSHOT",
      source_product_id: "source-1", snapshot_id: "snapshot-1", title: "1688 大容量旅行收纳袋",
      thumbnail_url: "https://example.test/source.jpg", supplier_name: "义乌收纳用品厂",
      purchase_price: "18.50", score: 86, classification: "RECOMMENDED", evidence: {},
      retention_until: "2026-08-10T00:00:00Z", candidate_id: "candidate-1",
      claimed_master_product_id: "product-1", row_version: 2,
    },
    master_product: { id: "product-1", product_code: "GX-SEL-RESULT-1", name: "1688 大容量旅行收纳袋", status: "DRAFT", row_version: 1 },
    replayed: false,
    external_write: false,
  });
  vi.mocked(api.updateSelectionProject).mockResolvedValue({ ...project, name: "俄罗斯收纳用品机会（修订）", row_version: 2 });
});

it("用可复用项目和版本化结果池承载选品入口，并认领进入统一智能编辑", async () => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/o/guangxu/w/ru-ozon/selection/projects"]}>
        <Routes>
          <Route path="/o/:organizationSlug/w/:workspaceSlug/selection/projects" element={<><SelectionWorkbenchPage /><LocationProbe /></>} />
          <Route path="/o/:organizationSlug/w/:workspaceSlug/products/master" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect(await screen.findByRole("heading", { name: "选品项目与结果池" })).toBeVisible();
  expect(screen.getByText("产品 / 市场选品")).toBeVisible();
  expect(await screen.findByText("俄罗斯收纳用品机会")).toBeVisible();
  expect(await screen.findByText("1688 大容量旅行收纳袋")).toBeVisible();
  expect(screen.getByRole("img", { name: "1688 大容量旅行收纳袋商品图" })).toBeVisible();
  expect(screen.getAllByText("推荐").length).toBeGreaterThan(0);
  expect(screen.getByText("不代表 1688 或 Ozon 全量市场")).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "编辑当前项目" }));
  expect(screen.getByDisplayValue("俄罗斯收纳用品机会")).toHaveValue("俄罗斯收纳用品机会");
  fireEvent.change(screen.getByLabelText("项目名称"), { target: { value: "俄罗斯收纳用品机会（修订）" } });
  fireEvent.click(screen.getByRole("button", { name: "保存修改" }));
  await waitFor(() => expect(api.updateSelectionProject).toHaveBeenCalledWith(
    "project-1",
    expect.objectContaining({ name: "俄罗斯收纳用品机会（修订）", expected_row_version: 1 }),
  ));

  fireEvent.click(screen.getByRole("button", { name: "认领并进入智能编辑" }));
  await waitFor(() => expect(api.claimSelectionResult).toHaveBeenCalledWith(
    "result-1",
    expect.objectContaining({ expected_row_version: 1 }),
  ));
  await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent(
    "/o/guangxu/w/ru-ozon/products/master?productId=product-1&origin=selection&panel=overview",
  ));
}, 30_000);

it("清楚标示真实数据覆盖和零外部写入，不用静态样例冒充全市场选品", async () => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/o/guangxu/w/ru-ozon/selection/projects"]}>
        <Routes><Route path="/o/:organizationSlug/w/:workspaceSlug/selection/projects" element={<SelectionWorkbenchPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect(await screen.findByText("当前真实覆盖")).toBeVisible();
  expect(await screen.findByText("系统已确认的 1688 来源快照")).toBeVisible();
  expect(await screen.findByText("全程未调用平台写入接口")).toBeVisible();
}, 15_000);
