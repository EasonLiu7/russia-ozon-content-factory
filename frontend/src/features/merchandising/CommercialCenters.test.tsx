import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";

import { CostWaterfall } from "./CostWaterfall";
import {
  ListingDryRunPage,
  ListingReadinessPage,
  ProductQualityPage,
  ProfitGatePage,
  ProfitSimulatorPage,
} from "./MerchandisingEntryPages";
import * as api from "./api";

vi.mock("./api", () => ({
  listMasterProducts: vi.fn(),
  listListingPackages: vi.fn(),
  createPricingQuote: vi.fn(),
  createListingPackage: vi.fn(),
  reviewListingPackage: vi.fn(),
  freezeListingPackage: vi.fn(),
  runListingDryRun: vi.fn(),
}));

class ResizeObserverStub implements ResizeObserver { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", ResizeObserverStub);
Object.defineProperty(window, "matchMedia", { configurable: true, value: vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })) });

const product = {
  id: "p1", product_code: "GX-001", name: "旅行收纳袋", brand: "光序", default_language: "zh-CN", status: "DRAFT", row_version: 2,
  variants: [{ id: "v1", sku_code: "GX-001-BLUE", option_values: { 颜色: "蓝色" }, barcode: null, status: "ACTIVE" }],
  sources: [{ id: "s1", source_type: "1688", external_id: "offer-1", url: null, supplier_name: "测试供应商", is_primary: true, purchase_price: "18.50", currency: "CNY", source_snapshot: {}, priority: 1 }],
  platform_mappings: [{ platform: "OZON", category_id: "170", type_id: "171", attributes: { values: { "85": "光序" }, required_attribute_ids: ["85"] }, packaging: { weight_g: 350 }, compliance: {}, rule_version: "ozon-live-v1", updated_at: "2026-07-31T00:00:00Z" }],
  pricing_quotes: [{ id: "q1", variant_id: "v1", platform: "OZON", currency: "RUB", recommended_price: "699.00", calculation: { purchase_cost_target: "231.25", logistics_cost: "300", platform_fee: "104.85", total_fixed_cost_target: "636.10", evaluated_sale_price: "699", profit: "62.90", margin_rate: "0.09", minimum_margin_rate: "0.10" }, gate: { passed: false, blockers: ["LOW_MARGIN_BLOCKED"] }, created_at: "2026-07-31T00:00:00Z" }],
  revisions: [], readiness: { has_primary_source: true, mapped_platforms: ["OZON"], listing_ready: false },
  production_summary: { identity: { thumbnail_url: "https://example.test/main.jpg", image_state: "AVAILABLE" as const, source_title: "1688 旅行收纳袋", source_platform: "1688", supplier_name: "测试供应商", variant_summary: "蓝色" }, stage: "PRICING" as const, stage_label: "定价与利润", blockers: ["LOW_MARGIN_BLOCKED"], next_action: { code: "RUN_PRICING", label: "调整售价" }, metrics: { sku_count: 1, source_count: 1, backup_source_count: 0, attribute_completion: 100, latest_margin_rate: "0.09" }, assignee: "运营 A" },
};
const listingPackage = { id: "pkg1", product_id: "p1", platform: "OZON", status: "FROZEN", validation: { blockers: [] }, payload: { title: "Дорожные сумки", description: "Описание", bullet_points: ["Легкий"], image_urls: ["https://example.test/a.jpg"], variants: [{}], category_id: "170", type_id: "171" }, dependency_snapshot: { product_version: 2, mapping_version: "ozon-live-v1", pricing_quote_ids: ["q1"], content_package_id: "content-1", image_package_ids: ["image-1"] }, digest: "a".repeat(64), frozen_at: "2026-07-31T00:00:00Z", created_at: "2026-07-31T00:00:00Z", external_write: false as const };

beforeEach(() => {
  vi.mocked(api.listMasterProducts).mockResolvedValue({ items: [product], total: 1 });
  vi.mocked(api.listListingPackages).mockResolvedValue({ items: [listingPackage], total: 1 });
});

function renderPage(element: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/o/g/w/o/products"]}><Routes><Route path="/o/:organizationSlug/w/:businessSpaceSlug/*" element={element} /></Routes></MemoryRouter></QueryClientProvider>);
}

it("成本瀑布展示收入、全部成本和利润的可解释拆解", () => {
  render(<CostWaterfall currency="RUB" calculation={product.pricing_quotes[0].calculation} />);
  expect(screen.getByText("销售收入")).toBeInTheDocument();
  expect(screen.getByText("采购成本")).toBeInTheDocument();
  expect(screen.getByText("跨境物流")).toBeInTheDocument();
  expect(screen.getByText("平台费用")).toBeInTheDocument();
  expect(screen.getByText("预计利润")).toBeInTheDocument();
});

it.each([
  [<ProductQualityPage />, "质量异常队列", "运营 A", "低利润"],
  [<ProfitSimulatorPage />, "成本瀑布", "费率与物流场景", "批量试算"],
  [<ProfitGatePage />, "低利润处置队列", "旅行收纳袋", "调整售价"],
  [<ListingReadinessPage />, "依赖版本快照", "旅行收纳袋", "冻结摘要"],
  [<ListingDryRunPage />, "字段定位", "旅行收纳袋", "Ozon 写接口调用"],
])("%s 提供专业中心所需的商用操作上下文", async (page, markerA, markerB, markerC) => {
  renderPage(page);
  expect((await screen.findAllByText(new RegExp(markerA))).length).toBeGreaterThan(0);
  expect((await screen.findAllByText(new RegExp(markerB))).length).toBeGreaterThan(0);
  expect((await screen.findAllByText(new RegExp(markerC))).length).toBeGreaterThan(0);
});
