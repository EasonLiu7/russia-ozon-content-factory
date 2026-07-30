import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { listMasterProducts } from "./api";
import { ProductWorkbenchPage } from "./ProductWorkbenchPage";

vi.mock("./api", () => ({ listMasterProducts: vi.fn() }));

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

it("展示平台无关商品、SKU 与待刊登就绪状态", async () => {
  vi.mocked(listMasterProducts).mockResolvedValue({
    total: 1,
    items: [{
      id: "p1",
      product_code: "GX-001",
      name: "旅行收纳袋",
      brand: "光序",
      default_language: "zh-CN",
      status: "DRAFT",
      row_version: 1,
      variants: [{ id: "v1", sku_code: "GX-001-BLUE", option_values: { 颜色: "蓝色" }, barcode: null, status: "ACTIVE" }],
      sources: [{ id: "s1", source_type: "1688", external_id: "offer-1", url: null, supplier_name: "供应商", is_primary: true, purchase_price: "18.50", currency: "CNY", source_snapshot: {} }],
      platform_mappings: [{ platform: "OZON", category_id: "170", type_id: "171" }],
      revisions: [],
      readiness: { has_primary_source: true, mapped_platforms: ["OZON"], listing_ready: true },
    }],
  });
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={queryClient}><ProductWorkbenchPage /></QueryClientProvider>);

  expect(await screen.findByText("旅行收纳袋")).toBeInTheDocument();
  expect(screen.getByText("GX-001-BLUE")).toBeInTheDocument();
  expect(screen.getAllByText("待刊登包已就绪")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "查看商品全链路" }));
  expect(screen.getByText("货源与平台映射")).toBeInTheDocument();
  expect(screen.getByText(/1688 · 供应商/)).toBeInTheDocument();
});
