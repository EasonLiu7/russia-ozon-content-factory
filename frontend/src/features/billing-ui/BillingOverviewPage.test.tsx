import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { apiClient } from "@/shared/api/client";

import { BillingOverviewPage } from "./BillingOverviewPage";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("shows three independent non-production projections without live payment actions", async () => {
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      addEventListener: vi.fn(),
      matches: false,
      removeEventListener: vi.fn(),
    })),
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.spyOn(apiClient, "request").mockResolvedValue({
    billing_mode: "NON_PRODUCTION",
    organization_id: "org",
    subscription: {
      plan_code: "internal-preview",
      status: "active",
      price_version: "preview-v1",
      amount_microunits: 0,
      currency: "USD",
      current_period_started_at: "2026-07-01T00:00:00Z",
      current_period_ends_at: "2099-12-31T23:59:59Z",
    },
    ai_resource: {
      currency: "USD",
      balance_microunits: 0,
      entries: [],
    },
    storage_resource: {
      total_byte_seconds: 0,
      by_category: { original: 0, generated: 0, frozen: 0, export: 0 },
      entries: [],
    },
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <BillingOverviewPage />
    </QueryClientProvider>,
  );

  expect((await screen.findAllByText("软件会员")).length).toBeGreaterThan(0);
  expect(screen.getByText("AI 资源")).toBeInTheDocument();
  expect(screen.getByText("存储资源")).toBeInTheDocument();
  expect(screen.getByText(/非生产账本预览/)).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: /升级会员/ }),
  ).toBeDisabled();
});
