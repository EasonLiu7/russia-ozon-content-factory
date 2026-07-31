import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router";

import { listListingPackages, listMasterProducts } from "./api";
import {
  CategoryAttributePage,
  ListingDryRunPage,
  ListingReadinessPage,
  ProductQualityPage,
  ProfitGatePage,
  ProfitSimulatorPage,
  SourcePairingPage,
} from "./MerchandisingEntryPages";

vi.mock("./api", () => ({
  listMasterProducts: vi.fn(), listListingPackages: vi.fn(), addProductSource: vi.fn(),
  refresh1688Source: vi.fn(), mapOzonProduct: vi.fn(), createPricingQuote: vi.fn(),
  createListingPackage: vi.fn(), reviewListingPackage: vi.fn(), freezeListingPackage: vi.fn(),
  runListingDryRun: vi.fn(),
}));

class ResizeObserverStub implements ResizeObserver { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", ResizeObserverStub);
Object.defineProperty(window, "matchMedia", { configurable: true, value: vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })) });

const product = {
  id: "p1", product_code: "GX-001", name: "旅行收纳袋", brand: "光序",
  default_language: "zh-CN", status: "DRAFT", row_version: 2,
  variants: [{ id: "v1", sku_code: "GX-001-BLUE", option_values: { 颜色: "蓝色" }, barcode: null, status: "ACTIVE" }],
  sources: [{ id: "s1", source_type: "1688", external_id: "offer-1", url: null, supplier_name: "测试供应商", is_primary: true, purchase_price: "18.50", currency: "CNY", source_snapshot: { differences: [{ field: "price", before: 18.5, after: 19 }] }, priority: 1 }],
  platform_mappings: [{ platform: "OZON", category_id: "170", type_id: "171", attributes: { values: { "85": "光序" }, required_attribute_ids: ["85"] }, packaging: { weight_g: 350 }, compliance: {}, rule_version: "ozon-live-v1", updated_at: "2026-07-31T00:00:00Z" }],
  pricing_quotes: [{ id: "q1", variant_id: "v1", platform: "OZON", currency: "RUB", recommended_price: "699.00", calculation: { evaluated_sale_price: "699", margin_rate: "0.18", minimum_margin_rate: "0.10" }, gate: { passed: true, blockers: [] }, created_at: "2026-07-31T00:00:00Z" }],
  revisions: [{ id: "r1", revision_type: "PRICING_QUOTED", snapshot: {} }],
  readiness: { has_primary_source: true, mapped_platforms: ["OZON"], listing_ready: true },
  production_summary: {
    identity: { thumbnail_url: "https://example.test/main.jpg", image_state: "AVAILABLE" as const, source_title: "1688 旅行收纳袋", source_platform: "1688", supplier_name: "测试供应商", variant_summary: "蓝色" },
    stage: "DRY_RUN" as const, stage_label: "刊登预检", blockers: [], next_action: { code: "RUN_DRY_RUN", label: "运行 Ozon Dry-run" },
    metrics: { sku_count: 1, source_count: 1, backup_source_count: 0, attribute_completion: 100, latest_margin_rate: "0.18" }, assignee: null,
  },
};
const listingPackage = { id: "pkg1", product_id: "p1", platform: "OZON", status: "FROZEN", validation: { blockers: [] }, payload: { title: "Дорожные сумки", description: "Описание", bullet_points: ["Легкий"], image_urls: ["https://example.test/a.jpg"], variants: [{}], category_id: "170", type_id: "171" }, dependency_snapshot: { product_id: "p1" }, digest: "a".repeat(64), frozen_at: "2026-07-31T00:00:00Z", created_at: "2026-07-31T00:00:00Z", external_write: false as const };

beforeEach(() => {
  vi.mocked(listMasterProducts).mockResolvedValue({ items: [product], total: 1 });
  vi.mocked(listListingPackages).mockResolvedValue({ items: [listingPackage], total: 1 });
});
afterEach(cleanup);

function renderPage(element: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/o/g/w/o/products"]}><Routes><Route path="/o/:organizationSlug/w/:businessSpaceSlug/*" element={element} /></Routes></MemoryRouter></QueryClientProvider>);
}

it.each([
  [<SourcePairingPage />, "货源配对", "供应商 / 货号", "来源变化"],
  [<CategoryAttributePage />, "类目与属性", "必填属性完成度", "规则版本"],
  [<ProductQualityPage />, "商品质检与生命周期", "具体问题", "版本审计"],
  [<ProfitSimulatorPage />, "利润模拟", "试算条件", "本次试算结果"],
  [<ProfitGatePage />, "价格与利润门禁", "实际试算售价", "门禁结论"],
  [<ListingReadinessPage />, "刊登准备池", "门禁 / 过期原因", "内容资源"],
  [<ListingDryRunPage />, "刊登校验与 Dry-run", "选择冻结商品包", "载荷预览与执行"],
])("%s 是独立业务工作台，而不是统一商品表抽屉", async (element, heading, markerA, markerB) => {
  renderPage(element);
  expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
  expect((await screen.findAllByText(new RegExp(markerA))).length).toBeGreaterThan(0);
  expect((await screen.findAllByText(new RegExp(markerB))).length).toBeGreaterThan(0);
});
