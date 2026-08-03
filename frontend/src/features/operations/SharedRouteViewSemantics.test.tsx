import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  getFinanceSummary,
  getFulfillmentObservation,
  getInsightSummary,
  getOperationsDashboard,
  listAutomationSuggestions,
} from "./api";
import { AutomationSuggestionsPage } from "./AutomationSuggestionsPage";
import { FinanceObservationPage } from "./FinanceObservationPage";
import { FulfillmentPage } from "./FulfillmentPage";
import { InsightObservationPage } from "./InsightObservationPage";
import { OperationsDashboardPage } from "./OperationsDashboardPage";

vi.mock("./api", () => ({
  decideAutomationSuggestion: vi.fn(),
  getFinanceSummary: vi.fn(),
  getFulfillmentObservation: vi.fn(),
  getInsightSummary: vi.fn(),
  getOperationsDashboard: vi.fn(),
  listAutomationSuggestions: vi.fn(),
  requestOzonFinanceSync: vi.fn(),
  requestOzonFulfillmentSync: vi.fn(),
  requestOzonInsightsSync: vi.fn(),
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

function renderAt(path: string, element: React.ReactNode) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <QueryClientProvider
        client={new QueryClient({
          defaultOptions: { queries: { retry: false } },
        })}
      >
        {element}
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getOperationsDashboard).mockResolvedValue({
    alerts: [],
    freshness: [],
    generated_at: "2026-08-03T00:00:00Z",
    metrics: {
      failed_syncs: 0,
      low_stock: 0,
      orders: 0,
      platform_net_result: "0",
      products: 0,
      returns: 0,
    },
  });
  vi.mocked(getInsightSummary).mockResolvedValue({
    availability: {
      ADVERTISING: "SEPARATE_AUTH_REQUIRED",
      ANALYTICS: "AVAILABLE",
      QUESTIONS: "AVAILABLE",
      REVIEWS: "REQUIRES_SUBSCRIPTION",
      STORE_HEALTH: "AVAILABLE",
    },
    latest_observed_at: "2026-08-03T00:00:00Z",
    observations: [
      {
        details: {},
        external_key: "health-1",
        label: "店铺评分",
        numeric_value: "4.8",
        observed_at: "2026-08-03T00:00:00Z",
        source_type: "STORE_HEALTH",
        status: "GOOD",
      },
      {
        details: {},
        external_key: "review-1",
        label: "买家评价",
        numeric_value: null,
        observed_at: "2026-08-03T00:00:00Z",
        source_type: "REVIEW",
        status: "NEW",
      },
    ],
  });
  vi.mocked(getFulfillmentObservation).mockResolvedValue({
    orders: [],
    returns: [
      {
        currency_code: "RUB",
        external_posting_number: "POSTING-1",
        external_return_id: "RETURN-1",
        observed_at: "2026-08-03T00:00:00Z",
        refund_amount: "99.00",
        return_date: "2026-08-03T00:00:00Z",
        return_reason: "尺码不符",
        status: "approved",
      },
    ],
  });
  vi.mocked(listAutomationSuggestions).mockResolvedValue({
    execution_enabled: false,
    external_write: false,
    items: [
      {
        category: "STOCK",
        created_at: "2026-08-03T00:00:00Z",
        execution_enabled: false,
        external_write: false,
        id: "approved-low",
        proposed_action: "补货 20 件",
        rationale: "库存低于安全线",
        risk_level: "LOW",
        status: "APPROVED",
        suggestion_key: "stock-approved-low",
        title: "低库存补货场景",
      },
      {
        category: "PRICE",
        created_at: "2026-08-03T00:00:00Z",
        execution_enabled: false,
        external_write: false,
        id: "proposed-medium",
        proposed_action: "价格下调 3%",
        rationale: "转化率连续下降",
        risk_level: "MEDIUM",
        status: "PROPOSED",
        suggestion_key: "price-proposed-medium",
        title: "中风险调价建议",
      },
      {
        category: "PRICE",
        created_at: "2026-08-03T00:00:00Z",
        execution_enabled: false,
        external_write: false,
        id: "proposed-high",
        proposed_action: "价格下调 25%",
        rationale: "价格明显高于竞品",
        risk_level: "HIGH",
        status: "PROPOSED",
        suggestion_key: "price-proposed-high",
        title: "高风险调价建议",
      },
      {
        category: "LISTING",
        created_at: "2026-08-03T00:00:00Z",
        execution_enabled: false,
        external_write: false,
        id: "rejected-low",
        proposed_action: "暂停刊登",
        rationale: "人工判断无需暂停",
        risk_level: "LOW",
        status: "REJECTED",
        suggestion_key: "listing-rejected-low",
        title: "已拒绝刊登建议",
      },
    ],
  });
  vi.mocked(getFinanceSummary).mockResolvedValue({
    commission_total: "-10.00",
    gross_sales: "100.00",
    latest_observed_at: "2026-08-03T00:00:00Z",
    platform_net_result: "90.00",
    transaction_count: 3,
    transactions: [
      {
        accruals_for_sale: "100.00",
        amount: "90.00",
        external_operation_id: "operation-order-1",
        external_posting_number: "ORDER-1",
        observed_at: "2026-08-03T00:00:00Z",
        operation_at: "2026-08-02T00:00:00Z",
        operation_name: "商品销售",
        operation_type: "SALE",
        sale_commission: "-10.00",
        transaction_type: "orders",
      },
      {
        accruals_for_sale: "0.00",
        amount: "-5.00",
        external_operation_id: "operation-fee-1",
        external_posting_number: null,
        observed_at: "2026-08-03T00:00:00Z",
        operation_at: "2026-08-02T01:00:00Z",
        operation_name: "仓储服务费",
        operation_type: "SERVICE_FEE",
        sale_commission: "-5.00",
        transaction_type: "services",
      },
      {
        accruals_for_sale: "0.00",
        amount: "20.00",
        external_operation_id: "operation-settlement-1",
        external_posting_number: null,
        observed_at: "2026-08-03T00:00:00Z",
        operation_at: "2026-08-02T02:00:00Z",
        operation_name: "平台调整",
        operation_type: "ADJUSTMENT",
        sale_commission: "0.00",
        transaction_type: "settlement",
      },
    ],
  });
});

describe("shared route view semantics", () => {
  it("focuses the dashboard on connection status for workbench-008", async () => {
    renderAt(
      "/workspace/dashboard?view=workbench-008",
      <OperationsDashboardPage />,
    );

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "连接与终端状态",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("数据新鲜度")).toBeInTheDocument();
    expect(screen.queryByText("统一异常中心")).not.toBeInTheDocument();
  });

  it("filters the shared insights page to store health for store-operations-073", async () => {
    renderAt(
      "/workspace/insights?view=store-operations-073",
      <InsightObservationPage />,
    );

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "店铺健康与违规",
      }),
    ).toBeInTheDocument();
    expect(await screen.findByText("店铺评分")).toBeInTheDocument();
    expect(screen.queryByText("买家评价")).not.toBeInTheDocument();
    expect(screen.queryByText("评价")).not.toBeInTheDocument();
    expect(screen.getByText("店铺健康数据")).toBeInTheDocument();
    expect(screen.getByText("STORE_HEALTH")).toBeInTheDocument();
    expect(screen.queryByText("评价数据")).not.toBeInTheDocument();
    expect(screen.queryByText("广告授权")).not.toBeInTheDocument();
  });

  it("opens returns by default for orders-after-sales-083", async () => {
    renderAt(
      "/workspace/orders?view=orders-after-sales-083",
      <FulfillmentPage />,
    );

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "退货与退款",
      }),
    ).toBeInTheDocument();
    const returnsTab = screen.getByRole("tab", { name: /退货与退款/ });
    expect(returnsTab).toHaveAttribute("aria-selected", "true");
    expect(
      await within(screen.getByRole("tabpanel")).findByText("RETURN-1"),
    ).toBeInTheDocument();
  });

  it("shows approved non-high-risk scenarios without decision actions", async () => {
    renderAt(
      "/workspace/automation/suggestions?view=automation-center-114",
      <AutomationSuggestionsPage />,
    );

    expect(await screen.findByText("低库存补货场景")).toBeInTheDocument();
    expect(screen.queryByText("中风险调价建议")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "批准建议" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "拒绝" })).not.toBeInTheDocument();
  });

  it("shows only proposed non-high-risk suggestions in the approval gate", async () => {
    renderAt(
      "/workspace/automation/suggestions?view=automation-center-118",
      <AutomationSuggestionsPage />,
    );

    expect(await screen.findByText("中风险调价建议")).toBeInTheDocument();
    expect(screen.queryByText("低库存补货场景")).not.toBeInTheDocument();
    expect(screen.queryByText("高风险调价建议")).not.toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "批准建议" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /拒\s*绝/u })).toBeInTheDocument();
  });

  it("forms a separate handoff queue without approval actions", async () => {
    renderAt(
      "/workspace/automation/suggestions?view=automation-center-121",
      <AutomationSuggestionsPage />,
    );

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "异常与人工接管",
      }),
    ).toBeInTheDocument();
    expect(await screen.findByText("高风险调价建议")).toBeInTheDocument();
    expect(screen.getByText("已拒绝刊登建议")).toBeInTheDocument();
    expect(screen.queryByText("低库存补货场景")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "批准建议" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "拒绝" })).not.toBeInTheDocument();
  });

  it.each([
    ["automation-center-114", "暂无已批准且非高风险的自动化场景候选"],
    ["automation-center-118", "当前没有待审批的低中风险建议"],
    ["automation-center-121", "当前没有高风险、已拒绝或已过期的接管事项"],
  ])("uses a queue-specific empty state for %s", async (viewId, emptyDescription) => {
    vi.mocked(listAutomationSuggestions).mockResolvedValueOnce({
      execution_enabled: false,
      external_write: false,
      items: [],
    });

    renderAt(
      `/workspace/automation/suggestions?view=${viewId}`,
      <AutomationSuggestionsPage />,
    );

    expect(await screen.findByText(emptyDescription)).toBeInTheDocument();
  });

  it("shows order-linked contribution rows and order-profit KPIs", async () => {
    renderAt(
      "/workspace/finance?view=finance-settlement-130",
      <FinanceObservationPage />,
    );

    expect(await screen.findByText("订单关联流水")).toBeInTheDocument();
    expect(await screen.findByText("ORDER-1", {}, { timeout: 5_000 })).toBeInTheDocument();
    expect(screen.queryByText("operation-fee-1")).not.toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "订单号" })).toBeInTheDocument();
  });

  it("shows all platform settlement flows with settlement-specific columns", async () => {
    renderAt(
      "/workspace/finance?view=finance-settlement-131",
      <FinanceObservationPage />,
    );

    expect(await screen.findByText("平台流水笔数")).toBeInTheDocument();
    expect(await screen.findByText("operation-order-1", {}, { timeout: 5_000 })).toBeInTheDocument();
    expect(await screen.findByText("operation-fee-1", {}, { timeout: 5_000 })).toBeInTheDocument();
    expect(await screen.findByText("operation-settlement-1", {}, { timeout: 5_000 })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "平台流水号" })).toBeInTheDocument();
  });

  it("shows only observed fee rows with fee-center KPIs and columns", async () => {
    renderAt(
      "/workspace/finance?view=finance-settlement-132",
      <FinanceObservationPage />,
    );

    expect(
      await screen.findByRole("heading", { level: 2, name: "费用中心" }),
    ).toBeInTheDocument();
    expect(screen.getByText("平台净结果不等于最终利润")).toBeInTheDocument();
    expect(screen.getByText("费用流水笔数")).toBeInTheDocument();
    expect(await screen.findByText("仓储服务费", {}, { timeout: 5_000 })).toBeInTheDocument();
    expect(screen.queryByText("平台调整")).not.toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "费用类型" })).toBeInTheDocument();
  });

  it("uses the selected dashboard view in the load-error title", async () => {
    vi.mocked(getOperationsDashboard).mockRejectedValueOnce(new Error("offline"));

    renderAt(
      "/workspace/dashboard?view=workbench-008",
      <OperationsDashboardPage />,
    );

    expect(await screen.findByText("连接与终端状态加载失败")).toBeInTheDocument();
    expect(screen.queryByText("经营总览加载失败")).not.toBeInTheDocument();
  });
});
