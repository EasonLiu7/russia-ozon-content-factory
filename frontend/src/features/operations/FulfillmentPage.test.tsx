import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";

import { getFulfillmentObservation } from "./api";
import { FulfillmentPage } from "./FulfillmentPage";

vi.mock("./api", () => ({
  getFulfillmentObservation: vi.fn(),
  requestOzonFulfillmentSync: vi.fn(),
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

it("shows FBS/FBO order and cancellation status without write controls", async () => {
  vi.mocked(getFulfillmentObservation).mockResolvedValue({
    orders: [{
      external_posting_number: "FBS-1",
      external_order_id: "101",
      fulfillment_mode: "FBS",
      status: "cancelled",
      substatus: "posting_canceled",
      cancellation_reason: "buyer cancelled",
      in_process_at: null,
      shipment_at: null,
      delivered_at: null,
      products: [{ sku: 1 }],
      observed_at: "2026-07-31T00:00:00Z",
    }],
    returns: [],
  });
  render(
    <MemoryRouter initialEntries={["/workspace/orders?view=orders-after-sales-074"]}>
      <QueryClientProvider client={new QueryClient()}>
        <FulfillmentPage />
      </QueryClientProvider>
    </MemoryRouter>,
  );
  expect(await screen.findByText("FBS-1")).toBeInTheDocument();
  expect(screen.getByText("buyer cancelled")).toBeInTheDocument();
  expect(screen.getByText("不会确认发货、取消订单、处理退货或执行退款。")).toBeInTheDocument();
});

it("keeps the fulfillment workspace semantics on a trailing-slash deep link", async () => {
  vi.mocked(getFulfillmentObservation).mockResolvedValue({ orders: [], returns: [] });
  render(
    <MemoryRouter initialEntries={["/workspace/fulfillment/"]}>
      <QueryClientProvider client={new QueryClient()}>
        <FulfillmentPage />
      </QueryClientProvider>
    </MemoryRouter>,
  );

  expect(
    await screen.findByRole("heading", { level: 2, name: "履约工作台" }),
  ).toBeInTheDocument();
});
