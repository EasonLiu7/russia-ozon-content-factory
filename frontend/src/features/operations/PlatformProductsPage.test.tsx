import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { listPlatformProducts, requestOzonCatalogSync } from "./api";
import { PlatformProductsPage } from "./PlatformProductsPage";

vi.mock("./api", () => ({
  listPlatformProducts: vi.fn(),
  requestOzonCatalogSync: vi.fn(),
}));

class ResizeObserverStub implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

vi.stubGlobal("ResizeObserver", ResizeObserverStub);
Object.defineProperty(window, "matchMedia", {
  configurable: true,
  value: vi.fn((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(() => true),
  })),
});

const renderPage = () => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <PlatformProductsPage />
    </QueryClientProvider>,
  );
};

describe("PlatformProductsPage", () => {
  it("renders normalized Ozon products and exposes a read-only sync action", async () => {
    vi.mocked(listPlatformProducts).mockResolvedValue({
      total: 1,
      items: [
        {
          id: "product-1",
          store_id: "store-1",
          platform_code: "OZON",
          external_product_id: "101",
          external_offer_id: "offer-101",
          name: "旅行收纳袋",
          description_category_id: "17028922",
          type_id: "17028923",
          visibility: "VISIBLE",
          is_archived: false,
          moderation_status: "approved",
          moderation_message: null,
          barcodes: ["4600000000101"],
          attributes: [],
          media_urls: ["https://cdn.example/101.jpg"],
          observed_at: "2026-07-31T00:00:00Z",
        },
      ],
    });
    vi.mocked(requestOzonCatalogSync).mockResolvedValue({
      status: "QUEUED",
      external_write: false,
    });

    renderPage();

    expect(await screen.findByText("旅行收纳袋")).toBeInTheDocument();
    expect(screen.getByText("offer-101")).toBeInTheDocument();
    expect(screen.getByText("只读同步，不会写入 Ozon")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "同步 Ozon 商品" }));
    expect(requestOzonCatalogSync).toHaveBeenCalledOnce();
  });

  it("shows an explicit empty-store state", async () => {
    vi.mocked(listPlatformProducts).mockResolvedValue({ items: [], total: 0 });

    renderPage();

    expect(
      await screen.findByText("测试店铺暂时没有商品"),
    ).toBeInTheDocument();
  });
});
