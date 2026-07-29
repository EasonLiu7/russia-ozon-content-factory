import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import { FactWorkbenchPage } from "./FactWorkbenchPage";

class ResizeObserverStub implements ResizeObserver {
  disconnect() {}
  observe() {}
  unobserve() {}
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});


function renderPage() {
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(() => true),
    })),
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <FactWorkbenchPage productId="product-42" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}


it("shows fact status, evidence source and conflict blockers", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({
        facts: [
          {
            id: "fact-1",
            product_id: "product-42",
            sku_id: null,
            fact_key: "material",
            value: "不锈钢",
            normalized_value: "不锈钢",
            unit: null,
            language: "zh-CN",
            scope: "PRODUCT",
            source_kind: "SNAPSHOT_FIELD",
            source_ref: "snapshot:20#attributes.material",
            confidence: 0.95,
            high_risk: true,
            status: "CONFIRMED",
            row_version: 2,
          },
          {
            id: "fact-2",
            product_id: "product-42",
            sku_id: null,
            fact_key: "material",
            value: "塑料",
            normalized_value: "塑料",
            unit: null,
            language: "zh-CN",
            scope: "PRODUCT",
            source_kind: "SNAPSHOT_FIELD",
            source_ref: "snapshot:21#attributes.material",
            confidence: 0.8,
            high_risk: true,
            status: "CONFIRMED",
            row_version: 2,
          },
        ],
        conflicting_fact_ids: ["fact-1", "fact-2"],
        summary: {
          total: 2,
          pending: 0,
          confirmed: 2,
          rejected: 0,
          conflicts: 2,
        },
      }),
    ),
  );

  renderPage();

  expect(await screen.findByText("商品事实证据")).toBeInTheDocument();
  expect(await screen.findByText("不锈钢")).toBeInTheDocument();
  expect(screen.getByText("snapshot:20#attributes.material")).toBeInTheDocument();
  expect(screen.getByText("存在 2 条冲突事实，冻结前必须完成裁决。")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "冻结事实包" })).toBeDisabled();
});


it("confirms a pending fact and refreshes the ledger", async () => {
  let reads = 0;
  const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      return Response.json({
        id: "fact-1",
        product_id: "product-42",
        sku_id: null,
        fact_key: "material",
        value: "不锈钢",
        normalized_value: "不锈钢",
        unit: null,
        language: "zh-CN",
        scope: "PRODUCT",
        source_kind: "SNAPSHOT_FIELD",
        source_ref: "snapshot:20",
        confidence: 0.95,
        high_risk: true,
        status: "CONFIRMED",
        row_version: 2,
      });
    }
    reads += 1;
    return Response.json({
      facts: [
        {
          id: "fact-1",
          product_id: "product-42",
          sku_id: null,
          fact_key: "material",
          value: "不锈钢",
          normalized_value: "不锈钢",
          unit: null,
          language: "zh-CN",
          scope: "PRODUCT",
          source_kind: "SNAPSHOT_FIELD",
          source_ref: "snapshot:20",
          confidence: 0.95,
          high_risk: true,
          status: reads === 1 ? "PENDING" : "CONFIRMED",
          row_version: reads === 1 ? 1 : 2,
        },
      ],
      conflicting_fact_ids: [],
      summary: {
        total: 1,
        pending: reads === 1 ? 1 : 0,
        confirmed: reads === 1 ? 0 : 1,
        rejected: 0,
        conflicts: 0,
      },
    });
  });
  vi.stubGlobal("fetch", fetcher);

  renderPage();
  fireEvent.click(await screen.findByRole("button", { name: "确认事实" }));

  await waitFor(() => expect(reads).toBe(2));
  const post = fetcher.mock.calls.find(([, init]) => init?.method === "POST");
  expect(String(post?.[0])).toBe(
    "/api/v1/products/product-42/facts/fact-1/decisions",
  );
  expect(JSON.parse(String(post?.[1]?.body))).toEqual({
    action: "CONFIRM",
    expected_version: 1,
    reason: "人工确认来源证据",
  });
  expect((await screen.findAllByText("已确认")).length).toBeGreaterThanOrEqual(1);
});
