import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import {
  getOzonProviderStatus,
  listPublicationDryRuns,
} from "./api";
import { PublicationDryRunPage } from "./PublicationDryRunPage";

vi.mock("./api", async (importOriginal) => {
  const original = await importOriginal<typeof import("./api")>();
  return {
    ...original,
    getOzonProviderStatus: vi.fn(),
    listPublicationDryRuns: vi.fn(),
  };
});

class ResizeObserverStub implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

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
vi.stubGlobal("ResizeObserver", ResizeObserverStub);

describe("PublicationDryRunPage", () => {
  it("shows verified Ozon read-only store context and keeps writes disabled", async () => {
    vi.mocked(getOzonProviderStatus).mockResolvedValue({
      enabled: true,
      configured: true,
      connected: true,
      store_reference: "ozon-test",
      seller_id: "1234567",
      seller_name: "Test Seller",
      warehouse_count: 1,
      external_write: false,
    });
    vi.mocked(listPublicationDryRuns).mockResolvedValue([]);
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <PublicationDryRunPage />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText("Ozon 真实只读连接已验证"),
    ).toBeInTheDocument();
    expect(screen.getByText("Test Seller")).toBeInTheDocument();
    expect(screen.getByText("不会写入 Ozon")).toBeInTheDocument();
  });
});
