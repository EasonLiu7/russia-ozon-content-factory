import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";

import { listListingPackages, listMasterProducts } from "./api";
import { MerchandisingWorkflowPage } from "./MerchandisingWorkflowPage";

vi.mock("./api", () => ({
  listMasterProducts: vi.fn(),
  listListingPackages: vi.fn(),
  addProductSource: vi.fn(),
  refresh1688Source: vi.fn(),
  mapOzonProduct: vi.fn(),
  createPricingQuote: vi.fn(),
  createListingPackage: vi.fn(),
  reviewListingPackage: vi.fn(),
  freezeListingPackage: vi.fn(),
  runListingDryRun: vi.fn(),
}));

class ResizeObserverStub implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal("ResizeObserver", ResizeObserverStub);
Object.defineProperty(window, "matchMedia", {
  configurable: true,
  value: vi.fn(() => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  })),
});

const product = {
  id: "p1",
  product_code: "GX-001",
  name: "旅行收纳袋",
  brand: "光序",
  default_language: "zh-CN",
  status: "DRAFT",
  row_version: 1,
  variants: [{
    id: "v1",
    sku_code: "GX-001-BLUE",
    option_values: { 颜色: "蓝色" },
    barcode: null,
    status: "ACTIVE",
  }],
  sources: [{
    id: "s1",
    source_type: "1688",
    external_id: "offer-1",
    url: null,
    supplier_name: "供应商",
    is_primary: true,
    purchase_price: "18.50",
    currency: "CNY",
    source_snapshot: { differences: [] },
    priority: 1,
  }],
  platform_mappings: [{ platform: "OZON", category_id: "170", type_id: "171" }],
  revisions: [],
  readiness: {
    has_primary_source: true,
    mapped_platforms: ["OZON"],
    listing_ready: false,
  },
};

beforeEach(() => {
  vi.mocked(listMasterProducts).mockResolvedValue({ total: 1, items: [product] });
  vi.mocked(listListingPackages).mockResolvedValue({ items: [], total: 0 });
});

function renderPage(mode: React.ComponentProps<typeof MerchandisingWorkflowPage>["mode"]) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <MerchandisingWorkflowPage mode={mode} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

it("货源配对入口展示真实商品并直接打开主备货源步骤", async () => {
  renderPage("sources");

  expect(await screen.findByRole("heading", { name: "货源配对" })).toBeInTheDocument();
  expect(await screen.findByText("供应商")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "管理主备货源" }));
  expect(screen.getByRole("tab", { name: "1. 主备货源", selected: true })).toBeInTheDocument();
});

it("利润门禁入口直接打开定价步骤", async () => {
  renderPage("pricing-gates");
  expect(await screen.findByRole("heading", { name: "价格与利润门禁" })).toBeInTheDocument();
  await screen.findByText("旅行收纳袋");
  fireEvent.click(screen.getByRole("button", { name: "执行利润门禁" }));
  expect(screen.getByRole("tab", { name: "3. 利润定价", selected: true })).toBeInTheDocument();
});

it("刊登准备池入口直接打开商品包步骤", async () => {
  renderPage("readiness");
  expect(await screen.findByRole("heading", { name: "刊登准备池" })).toBeInTheDocument();
  await screen.findByText("旅行收纳袋");
  expect(screen.getAllByText("仍有门禁未通过")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "处理并冻结商品包" }));
  expect(
    screen.getByRole("tab", { name: "5. 审核、冻结与 dry-run", selected: true }),
  ).toBeInTheDocument();
});
