import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";

import { createProductionJob } from "./api";
import { BatchActionBar } from "./BatchActionBar";

vi.mock("./api", () => ({ createProductionJob: vi.fn() }));

beforeEach(() => vi.mocked(createProductionJob).mockReset());

it("只对显式勾选商品执行批量任务并展示逐项结果", async () => {
  vi.mocked(createProductionJob).mockResolvedValue({
    id: "job-1",
    action: "ASSIGN_OWNER",
    status: "COMPLETED_WITH_ERRORS",
    summary: { total: 2, succeeded: 1, failed: 1 },
    items: [
      { product_id: "p1", status: "SUCCEEDED", code: "OWNER_ASSIGNED", message: "负责人已分配", output: {} },
      { product_id: "p2", status: "FAILED", code: "PRODUCT_NOT_FOUND", message: "商品不存在", output: {} },
    ],
    created_at: "2026-08-01T00:00:00Z",
    completed_at: "2026-08-01T00:00:01Z",
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
      <BatchActionBar selectedProductIds={["p1", "p2"]} onClear={vi.fn()} onFinished={vi.fn()} />
    </QueryClientProvider>,
  );

  fireEvent.click(screen.getByRole("button", { name: "分配给我" }));

  await waitFor(() => expect(createProductionJob).toHaveBeenCalledWith("ASSIGN_OWNER", ["p1", "p2"], { assignee_account_id: "CURRENT" }));
  expect(await screen.findByText("成功 1，失败 1")).toBeInTheDocument();
  expect(screen.getByText("商品不存在")).toBeInTheDocument();
});
