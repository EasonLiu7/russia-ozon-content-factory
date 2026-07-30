import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { getCommerceObservation, requestOzonCommerceSync } from "./api";
import { CommerceObservationPage } from "./CommerceObservationPage";

vi.mock("./api", () => ({
  getCommerceObservation: vi.fn(),
  requestOzonCommerceSync: vi.fn(),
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

const renderPage = () =>
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: {
            queries: { retry: false },
            mutations: { retry: false },
          },
        })
      }
    >
      <CommerceObservationPage />
    </QueryClientProvider>,
  );

describe("CommerceObservationPage", () => {
  it("renders read-only commerce data and queues a safe sync", async () => {
    vi.mocked(getCommerceObservation).mockResolvedValue({
      prices: [{
        external_product_id: "101",
        external_offer_id: "offer-101",
        currency_code: "RUB",
        retail_price: "1990.00",
        marketing_price: "1790.00",
        old_price: "2290.00",
        min_price: "1690.00",
        observed_at: "2026-07-31T00:00:00Z",
      }],
      inventory: [],
      warehouses: [],
      promotions: [],
    });
    vi.mocked(requestOzonCommerceSync).mockResolvedValue({
      status: "QUEUED",
      external_write: false,
    });

    renderPage();

    expect(await screen.findByText("1990.00 RUB")).toBeInTheDocument();
    expect(
      screen.getByText("当前只观测，不改价、不改库存、不报名促销"),
    ).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: "同步只读快照" }),
    );
    expect(requestOzonCommerceSync).toHaveBeenCalledOnce();
  }, 10_000);
});
