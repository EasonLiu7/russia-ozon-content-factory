import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router";

import {
  claim1688Product,
  createSelfOwnedBatch,
  listListingPackages,
  listIntakeCandidates,
  listMasterProducts,
} from "./api";
import { ProductWorkbenchPage } from "./ProductWorkbenchPage";

vi.mock("./api", () => ({
  listMasterProducts: vi.fn(),
  listIntakeCandidates: vi.fn(),
  claim1688Product: vi.fn(),
  createSelfOwnedBatch: vi.fn(),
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

beforeEach(() => {
  vi.mocked(claim1688Product).mockReset();
  vi.mocked(createSelfOwnedBatch).mockReset();
  vi.mocked(listListingPackages).mockResolvedValue({ items: [], total: 0 });
  vi.mocked(listIntakeCandidates).mockResolvedValue({ items: [], total: 0 });
});

it("展示真实商品生命周期、主备货源与可操作建档入口", async () => {
  vi.mocked(listMasterProducts).mockResolvedValue({
    total: 1,
    items: [{
      id: "p1",
      catalog_product_id: "catalog-p1",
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
      platform_mappings: [{
        platform: "OZON", category_id: "170", type_id: "171",
        attributes: { values: { "85": "光序" }, required_attribute_ids: ["85"] },
        packaging: {}, compliance: {}, rule_version: "manual-v1",
        updated_at: "2026-07-31T00:00:00Z",
      }],
      pricing_quotes: [],
      revisions: [],
      readiness: {
        has_primary_source: true,
        mapped_platforms: ["OZON"],
        listing_ready: true,
      },
      production_summary: {
        identity: {
          thumbnail_url: "https://example.test/main.jpg",
          image_state: "AVAILABLE",
          source_title: "1688 旅行收纳袋",
          source_platform: "1688",
          supplier_name: "供应商",
          variant_summary: "蓝色",
        },
        stage: "DRY_RUN",
        stage_label: "刊登预检",
        blockers: [],
        next_action: { code: "RUN_DRY_RUN", label: "运行 Ozon Dry-run" },
        metrics: {
          sku_count: 1,
          source_count: 1,
          backup_source_count: 0,
          attribute_completion: 100,
          latest_margin_rate: null,
        },
        assignee: null,
      },
    }],
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/o/guangxu/w/ozon/products/master"]}>
        <Routes>
          <Route
            path="/o/:organizationSlug/w/:businessSpaceSlug/products/master"
            element={<ProductWorkbenchPage />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect(await screen.findByText("旅行收纳袋")).toBeInTheDocument();
  expect(screen.getByText("产品 / 商品生产")).toBeInTheDocument();
  expect(screen.getAllByText(/GX-001 · 1 SKU/).length).toBeGreaterThan(0);
  expect(screen.getByText("刊登就绪")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "运行 Ozon Dry-run" }));
  expect(screen.getByText("商品生产进度")).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "来源与事实" })).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "平台版本与类目属性" })).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "利润与定价" })).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "目标市场内容与图片" })).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "发布准备与 Dry-run" })).toBeInTheDocument();
  expect(screen.getAllByText(/1688 · 供应商/).length).toBeGreaterThan(0);
  fireEvent.click(screen.getByRole("button", { name: "创建标准商品" }));
  expect(screen.getByText("认领真实 1688 快照")).toBeInTheDocument();
  expect(screen.getByText("自有供应链建档")).toBeInTheDocument();
}, 30_000);

it("刷新带商品上下文的工作台后仍提供 SKU 配置与事实证据实体入口", async () => {
  vi.mocked(listMasterProducts).mockResolvedValue({
    total: 1,
    items: [{
      id: "master-42",
      catalog_product_id: "catalog-42",
      product_code: "GX-042",
      name: "可追溯收纳盒",
      brand: null,
      default_language: "zh-CN",
      status: "DRAFT",
      row_version: 1,
      variants: [{ id: "variant-42", sku_code: "GX-042-A", option_values: {}, barcode: null, status: "ACTIVE" }],
      sources: [], platform_mappings: [], pricing_quotes: [], revisions: [],
      readiness: { has_primary_source: false, mapped_platforms: [], listing_ready: false },
      production_summary: {
        identity: { thumbnail_url: "https://example.test/catalog-42.jpg", image_state: "AVAILABLE", source_title: "可追溯收纳盒", source_platform: "SELF_OWNED", supplier_name: "测试供应商", variant_summary: "1 个 SKU" },
        stage: "SOURCE", stage_label: "货源准备", blockers: ["PRIMARY_SOURCE_REQUIRED"], next_action: { code: "EDIT_SOURCES", label: "补充主货源" },
        metrics: { sku_count: 1, source_count: 0, backup_source_count: 0, attribute_completion: 0, latest_margin_rate: null }, assignee: null,
      },
    }],
  });
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/o/guangxu/w/ru-ozon/products/master?productId=master-42&panel=overview"]}>
        <Routes>
          <Route path="/o/:organizationSlug/w/:businessSpaceSlug/products/master" element={<ProductWorkbenchPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect(await screen.findByLabelText("商品生产进度")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "SKU 制作配置" })).toHaveAttribute(
    "href",
    "/o/guangxu/w/ru-ozon/products/catalog-42/skus",
  );
  expect(screen.getByRole("link", { name: "事实证据" })).toHaveAttribute(
    "href",
    "/o/guangxu/w/ru-ozon/products/catalog-42/facts",
  );
}, 15_000);

it("以可辨识商品队列和同页作业面板承载日常生产而不是步骤跳转", async () => {
  vi.mocked(listMasterProducts).mockResolvedValue({
    total: 1,
    items: [{
      id: "p-commercial",
      product_code: "GX-COMMERCIAL-001",
      name: "加厚旅行收纳袋",
      brand: null,
      default_language: "zh-CN",
      status: "DRAFT",
      row_version: 1,
      variants: [{ id: "v1", sku_code: "GX-COMMERCIAL-001-BLUE", option_values: { 颜色: "蓝色" }, barcode: null, status: "ACTIVE" }],
      sources: [{ id: "s1", source_type: "1688", external_id: "offer-1", url: null, supplier_name: "义乌收纳用品厂", is_primary: true, purchase_price: "18.50", currency: "CNY", source_snapshot: { differences: [] }, priority: 1 }],
      platform_mappings: [], pricing_quotes: [], revisions: [],
      readiness: { has_primary_source: true, mapped_platforms: [], listing_ready: false },
      production_summary: {
        identity: { thumbnail_url: "https://example.test/bag.jpg", image_state: "AVAILABLE", source_title: "1688 大容量旅行收纳袋", source_platform: "1688", supplier_name: "义乌收纳用品厂", variant_summary: "蓝色" },
        stage: "MAPPING", stage_label: "类目与属性", blockers: ["PLATFORM_MAPPING_REQUIRED"], next_action: { code: "EDIT_PLATFORM_MAPPING", label: "完善类目与属性" },
        metrics: { sku_count: 1, source_count: 1, backup_source_count: 0, attribute_completion: 0, latest_margin_rate: null }, assignee: null,
      },
    }],
  });
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/o/guangxu/w/ozon/products/master"]}>
        <Routes>
          <Route path="/o/:organizationSlug/w/:businessSpaceSlug/products/master" element={<ProductWorkbenchPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect((await screen.findAllByRole("img", { name: "加厚旅行收纳袋主图" })).length).toBeGreaterThan(0);
  expect(
    screen.getByRole("navigation", { name: "商品生产流程" }),
  ).toHaveClass("gx-workflow-navigator--sticky");
  expect(
    screen.getByRole("navigation", { name: "商品生产流程" }).closest(".gx-product-workbench-flow"),
  ).toContainElement(screen.getByRole("tab", { name: "全部商品 1" }));
  expect(screen.getAllByText("1688 大容量旅行收纳袋").length).toBeGreaterThan(0);
  expect(screen.getByRole("tab", { name: "全部商品 1" })).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "待补属性 1" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "完善类目与属性" }));
  expect(screen.getByText("商品生产进度")).toBeInTheDocument();
  expect(screen.queryByText("P1-S02 商品生产闭环")).not.toBeInTheDocument();
}, 15_000);

it("商品认领入口直接展示标准化建档语义而不是总工作台标题", async () => {
  vi.mocked(listMasterProducts).mockResolvedValue({ total: 0, items: [] });
  vi.mocked(listIntakeCandidates).mockResolvedValue({
    total: 1,
    items: [{
      source_product_id: "source-1",
      snapshot_id: "snapshot-1234567890",
      supplier_product_id: "1688-9988",
      url: "https://detail.1688.com/offer/1688-9988.html",
      title: "1688 旅行收纳袋候选",
      thumbnail_url: "https://img.example.test/1688-9988.webp",
      sku_count: 4,
      confirmed_at: "2026-07-31T00:00:00Z",
      claimed: false,
      claimed_master_product_id: null,
    }],
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <ProductWorkbenchPage focus="intake" />
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect(await screen.findByRole("heading", { name: "商品认领与标准化" })).toBeInTheDocument();
  expect(screen.getByText("产品 / 商品生产")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "认领或创建商品" })).toBeInTheDocument();
  expect(screen.queryByText("P1-S02 全链路工作区")).not.toBeInTheDocument();
  expect(await screen.findByText("1688 旅行收纳袋候选")).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "1688 旅行收纳袋候选商品图" })).toBeInTheDocument();
  expect(screen.getByText("货号 1688-9988")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "认领并进入智能编辑" })).toBeEnabled();
}, 15_000);
