import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, it, vi } from "vitest";

import { getFinanceSummary } from "./api";
import { FinanceObservationPage } from "./FinanceObservationPage";

vi.mock("./api", () => ({ getFinanceSummary: vi.fn(), requestOzonFinanceSync: vi.fn() }));
class ResizeObserverStub implements ResizeObserver { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", ResizeObserverStub);
Object.defineProperty(window, "matchMedia", { configurable: true, value: vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })) });

it("labels platform net result without presenting it as final profit", async () => {
  vi.mocked(getFinanceSummary).mockResolvedValue({
    transactions: [], gross_sales: "1990.00", commission_total: "-298.50",
    platform_net_result: "1500.25", transaction_count: 1,
    latest_observed_at: "2026-07-31T00:00:00Z",
  });
  render(
    <MemoryRouter initialEntries={["/workspace/finance?view=finance-settlement-130"]}>
      <QueryClientProvider client={new QueryClient()}>
        <FinanceObservationPage />
      </QueryClientProvider>
    </MemoryRouter>,
  );
  expect(await screen.findByText("订单平台贡献不等于最终利润")).toBeInTheDocument();
  expect(screen.getByText(/采购、物流、税费与汇率成本尚未接入/)).toBeInTheDocument();
});
