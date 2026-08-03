import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";

import { ContentStudioPage } from "@/features/content/ContentStudioPage";
import { ImageStudioPage } from "@/features/images/ImageStudioPage";
import { ListingReadinessPage } from "./MerchandisingEntryPages";
import * as contentApi from "@/features/content/api";
import * as imageApi from "@/features/images/api";
import * as merchandisingApi from "./api";
import * as evidenceApi from "@/features/evidence/api";

vi.mock("./api", () => ({
  listMasterProducts: vi.fn(),
  listListingPackages: vi.fn(),
  createListingPackage: vi.fn(),
  reviewListingPackage: vi.fn(),
  freezeListingPackage: vi.fn(),
}));
vi.mock("@/features/content/api", () => ({
  listContentDrafts: vi.fn(),
  listContentPackages: vi.fn(),
  generateContentDraft: vi.fn(),
}));
vi.mock("@/features/images/api", () => ({
  getImageProviderStatus: vi.fn(),
  listImageJobs: vi.fn(),
  listImageAssets: vi.fn(),
  listImagePackages: vi.fn(),
  createImageBatch: vi.fn(),
  startImageJob: vi.fn(),
  reviewImageAsset: vi.fn(),
  freezeImageAsset: vi.fn(),
}));
vi.mock("@/features/evidence/api", () => ({ listProductFactPackages: vi.fn() }));

class ResizeObserverStub implements ResizeObserver { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", ResizeObserverStub);
Object.defineProperty(window, "matchMedia", { configurable: true, value: vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })) });

const product = {
  id: "master-1", product_code: "GX-001", name: "旅行收纳袋", brand: "光序",
  default_language: "zh-CN", status: "DRAFT", row_version: 1,
  catalog_product_id: "catalog-1",
  variants: [{ id: "variant-1", sku_code: "GX-001-A", option_values: {}, barcode: null, status: "ACTIVE" }],
  sources: [{ id: "source-1", source_type: "1688", external_id: "1688-1", url: null, supplier_name: "供应商", is_primary: true, purchase_price: "18", currency: "CNY", source_snapshot: {}, priority: 1, catalog_product_id: "catalog-1" }],
  platform_mappings: [], pricing_quotes: [], revisions: [],
  readiness: { has_primary_source: true, mapped_platforms: [], listing_ready: false },
  production_summary: {
    identity: { thumbnail_url: null, image_state: "MISSING" as const, source_title: "旅行收纳袋", source_platform: "1688", supplier_name: "供应商", variant_summary: "1 个 SKU" },
    stage: "MAPPING" as const, stage_label: "类目与属性", blockers: ["PLATFORM_MAPPING_REQUIRED"], next_action: { code: "EDIT_PLATFORM_MAPPING", label: "完善类目与属性" },
    metrics: { sku_count: 1, source_count: 1, backup_source_count: 0, attribute_completion: 0, latest_margin_rate: null }, assignee: null,
  },
};

beforeEach(() => {
  vi.mocked(merchandisingApi.listMasterProducts).mockResolvedValue({ items: [product], total: 1 });
  vi.mocked(merchandisingApi.listListingPackages).mockResolvedValue({ items: [], total: 0 });
  vi.mocked(contentApi.listContentDrafts).mockResolvedValue([]);
  vi.mocked(contentApi.listContentPackages).mockResolvedValue([{ id: "content-1", product_id: "catalog-1", content_draft_id: "draft-1", content_draft_version: 1, digest: "a".repeat(64), payload: { title: "Органайзер", bullets: ["Легкий"], description: "Описание" } }]);
  vi.mocked(imageApi.getImageProviderStatus).mockResolvedValue({ enabled: true, configured: true, model: "gpt-image-2", profile: "test", external_calls_allowed: true });
  vi.mocked(imageApi.listImageJobs).mockResolvedValue([]);
  vi.mocked(imageApi.listImageAssets).mockResolvedValue([]);
  vi.mocked(imageApi.listImagePackages).mockResolvedValue([{ id: "image-1", image_asset_id: "asset-1", digest: "b".repeat(64), payload: { image_type: "MAIN" }, external_write: false }]);
  vi.mocked(evidenceApi.listProductFactPackages).mockResolvedValue([{ id: "fact-1", product_id: "catalog-1", version: 2, digest: "c".repeat(64), fact_count: 8, payload: {} }]);
});

function renderPage(node: React.ReactNode, url = "/?productId=master-1") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[url]}>{node}</MemoryRouter></QueryClientProvider>);
}

it("内容工作台从标准商品选择冻结事实包，不要求运营人员复制内部 ID", async () => {
  renderPage(<ContentStudioPage />);
  expect(screen.getByText("AI工作台 / 智能内容")).toBeInTheDocument();
  expect(await screen.findByLabelText("标准商品")).toBeInTheDocument();
  expect(await screen.findByText("GX-001 / 旅行收纳袋")).toBeInTheDocument();
  expect(await screen.findByLabelText("冻结事实包")).toBeInTheDocument();
  expect(await screen.findByText(/版本 2 · 8 条事实/)).toBeInTheDocument();
  expect(screen.queryByLabelText("商品 ID")).not.toBeInTheDocument();
  expect(screen.queryByLabelText("冻结事实包 ID")).not.toBeInTheDocument();
  expect(await screen.findByText("旅行收纳袋")).toBeInTheDocument();
  expect(screen.getByText("版本对比")).toBeInTheDocument();
});

it("图片工坊自动关联标准商品与冻结内容包", async () => {
  renderPage(<ImageStudioPage />);
  expect(screen.getByText("AI工作台 / 智能图片")).toBeInTheDocument();
  expect(await screen.findByLabelText("标准商品")).toBeInTheDocument();
  expect(await screen.findByText("GX-001 / 旅行收纳袋")).toBeInTheDocument();
  expect(await screen.findByLabelText("冻结内容包")).toBeInTheDocument();
  expect(await screen.findByText(/内容版本 1/)).toBeInTheDocument();
  expect(screen.queryByLabelText("商品 ID")).not.toBeInTheDocument();
  expect(await screen.findByText("旅行收纳袋")).toBeInTheDocument();
  expect(screen.getByText("失败恢复队列")).toBeInTheDocument();
  expect(screen.getByText("图片版本画廊")).toBeInTheDocument();
});

it("刊登准备池使用冻结内容和图片版本组装商品包", async () => {
  renderPage(<ListingReadinessPage />);
  const createButton = await screen.findByRole("button", { name: "生成待刊登商品包" });
  await vi.waitFor(() => expect(createButton).toBeEnabled());
  fireEvent.click(createButton);
  expect(await screen.findByText("冻结内容版本")).toBeInTheDocument();
  expect(screen.getByText("冻结图片版本")).toBeInTheDocument();
  expect(screen.queryByLabelText("图片 URL（每行一个）")).not.toBeInTheDocument();
});
