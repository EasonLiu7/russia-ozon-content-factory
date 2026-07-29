import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { PropsWithChildren } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  ImportJobListItem,
  ImportJobListPage,
  ImportJobStatus,
} from "./api";
import { ImportListPage } from "./ImportListPage";

vi.mock("./ImportUploadDrawer", () => ({
  ImportUploadDrawer: ({ open }: { open: boolean }) =>
    open ? (
      <div aria-label="新建自有商品导入" role="dialog">
        <button disabled type="button">
          开始导入
        </button>
      </div>
    ) : null,
}));

const nativeGetComputedStyle = window.getComputedStyle.bind(window);

class ResizeObserverStub implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function matchMediaStub(query: string): MediaQueryList {
  return {
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(() => true),
  };
}

function item(
  id: string,
  status: ImportJobStatus,
  overrides: Partial<ImportJobListItem> = {},
): ImportJobListItem {
  return {
    id,
    status,
    supplier_product_id: `supplier-${id}`,
    title_zh: `商品 ${id}`,
    declared_asset_count: 2,
    declared_sku_count: 3,
    snapshot_id: null,
    source_product_id: null,
    retry_count: 0,
    next_retry_at: null,
    error_code: null,
    last_error_request_id: null,
    created_at: "2026-07-27T00:00:00Z",
    updated_at: "2026-07-27T00:00:00Z",
    ...overrides,
  };
}

function page(
  items: readonly ImportJobListItem[],
  nextCursor: string | null = null,
): ImportJobListPage {
  return { items, next_cursor: nextCursor };
}

function jsonResponse(value: unknown): Response {
  return new Response(JSON.stringify(value), {
    headers: { "Content-Type": "application/json" },
    status: 200,
  });
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { gcTime: Infinity, retry: false },
    },
  });

  function Wrapper({ children }: PropsWithChildren) {
    return (
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>{children}</MemoryRouter>
      </QueryClientProvider>
    );
  }

  return {
    queryClient,
    ...render(<ImportListPage />, { wrapper: Wrapper }),
  };
}

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);
  vi.stubGlobal("matchMedia", vi.fn(matchMediaStub));
  vi.spyOn(window, "getComputedStyle").mockImplementation((element) =>
    nativeGetComputedStyle(element),
  );
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("ImportListPage", () => {
  it("labels self-owned product imports and renders only the approved API-backed columns", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          page([
            item("self-owned-job", "SUCCEEDED", {
              snapshot_id: "00000000-0000-0000-0000-000000000456",
              source_product_id: "00000000-0000-0000-0000-000000000123",
            }),
          ]),
        ),
      ),
    );

    renderPage();

    expect(
      await screen.findByRole("heading", { name: "自有商品导入" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "当前仅支持导入已按 1688 清单 v1.1 整理、且包含素材文件的自有或合作货盘；网页抓取请进入“采集任务”，通用 Excel/CSV 自有货盘模板仍在规划。",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "新建自有商品导入" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("商品 self-owned-job")).toBeInTheDocument();
    for (const title of [
      "自有商品",
      "任务编号",
      "处理状态",
      "SKU",
      "素材",
      "创建时间",
      "已生成产物",
      "最近更新",
      "异常与恢复",
      "结果与操作",
    ]) {
      expect(screen.getByRole("columnheader", { name: title })).toBeInTheDocument();
    }
    expect(screen.getByText("self-own")).toBeInTheDocument();
    expect(screen.getByText("商品 self-owned-job")).toBeInTheDocument();
    expect(
      screen.getByText("来源商品编号：supplier-self-owned-job"),
    ).toBeInTheDocument();
    expect(screen.getByText("商品 00000000")).toBeInTheDocument();
    expect(screen.getByText("快照 00000000")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "配置 SKU" })).toHaveAttribute(
      "href",
      "/workspace/products/00000000-0000-0000-0000-000000000123/skus",
    );
    expect(screen.queryByRole("columnheader", { name: "声明数量" })).not.toBeInTheDocument();
    expect(screen.queryByText("资料导入")).not.toBeInTheDocument();
  }, 10_000);

  it("shows null, single and dual API-backed import products without inventing facts", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          page([
            item("none", "QUEUED"),
            item("snapshot-only", "VALIDATING", {
              snapshot_id: "11111111-1111-4111-8111-111111111111",
            }),
            item("product-only", "SUCCEEDED", {
              source_product_id: "22222222-2222-4222-8222-222222222222",
            }),
            item("dual", "SUCCEEDED", {
              snapshot_id: "33333333-3333-4333-8333-333333333333",
              source_product_id: "44444444-4444-4444-8444-444444444444",
            }),
          ]),
        ),
      ),
    );

    renderPage();

    expect(await screen.findByText("商品 none")).toBeInTheDocument();
    expect(screen.getByText("尚未生成")).toBeInTheDocument();
    expect(screen.getByText("快照 11111111")).toBeInTheDocument();
    expect(screen.getByText("商品 22222222")).toBeInTheDocument();
    expect(screen.getByText("快照 33333333")).toBeInTheDocument();
    expect(screen.getByText("商品 44444444")).toBeInTheDocument();
  });

  it("uses an opaque cursor stack and resets it when the status filter changes", async () => {
    const user = userEvent.setup();
    const requestedUrls: string[] = [];
    const requestInits: Array<RequestInit | undefined> = [];
    const opaqueCursor = "opaque.+/cursor==";
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const requestPath = String(input);
        requestedUrls.push(requestPath);
        requestInits.push(init);
        const url = new URL(requestPath, "http://app.test");
        const cursor = url.searchParams.get("cursor");
        const status = url.searchParams.get("status");
        if (status === "SUCCEEDED") {
          return jsonResponse(
            page([item("filtered", "SUCCEEDED")]),
          );
        }
        if (cursor === opaqueCursor) {
          return jsonResponse(page([item("second", "QUEUED")]));
        }
        return jsonResponse(
          page([item("first", "QUEUED")], opaqueCursor),
        );
      }),
    );

    renderPage();
    expect(await screen.findByText("商品 first")).toBeInTheDocument();
    const initialRequest = new URL(requestedUrls[0], "http://app.test");
    expect(initialRequest.pathname).toBe("/api/v1/imports");
    expect(initialRequest.searchParams.get("limit")).toBe("20");
    expect(requestInits[0]).toMatchObject({ credentials: "include" });

    const nextPageButton = screen.getByRole("button", { name: "下一页" });
    act(() => {
      nextPageButton.click();
      nextPageButton.click();
    });
    expect(await screen.findByText("商品 second")).toBeInTheDocument();
    const nextRequest = requestedUrls.at(-1);
    expect(
      new URL(nextRequest!, "http://app.test").searchParams.get("cursor"),
    ).toBe(opaqueCursor);

    await user.click(screen.getByRole("button", { name: "上一页" }));
    expect(await screen.findByText("商品 first")).toBeInTheDocument();

    await user.click(screen.getByLabelText("导入状态筛选"));
    await user.click(await screen.findByRole("option", { name: "已成功" }));
    expect(await screen.findByText("商品 filtered")).toBeInTheDocument();
    const filteredRequest = new URL(
      requestedUrls.at(-1)!,
      "http://app.test",
    );
    expect(filteredRequest.searchParams.get("status")).toBe("SUCCEEDED");
    expect(filteredRequest.searchParams.get("cursor")).toBeNull();
  }, 10_000);

  it("renders safe recovery actions and only links successful rows with a product id", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          page([
            item("retryable", "FAILED_RETRYABLE", {
              error_code: "DATABASE_TEMPORARILY_UNAVAILABLE",
              last_error_request_id: "request-retryable",
              retry_count: 2,
              next_retry_at: "2026-07-27T00:05:00Z",
            }),
            item("blocked-request", "FAILED_BLOCKED", {
              error_code: "UNKNOWN stack SQL https://private/object-key",
              last_error_request_id: "request-blocked",
            }),
            item("blocked-task", "FAILED_BLOCKED", {
              error_code: "UNKNOWN",
            }),
            item("success-linked", "SUCCEEDED", {
              source_product_id: "00000000-0000-0000-0000-000000000123",
            }),
            item("success-unlinked", "SUCCEEDED"),
          ]),
        ),
      ),
    );

    renderPage();
    expect(await screen.findByText("商品 retryable")).toBeInTheDocument();

    expect(
      screen.getAllByRole("button", { name: "刷新状态" }),
    ).toHaveLength(1);
    expect(screen.queryByText("立即重跑")).not.toBeInTheDocument();
    expect(screen.getByText("请求 ID：request-blocked")).toBeInTheDocument();
    expect(
      screen.getByText(
        "任务 ID：blocked-task，请联系技术支持",
      ),
    ).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(
      /stack SQL|https:\/\/private|object-key/u,
    );

    const skuLinks = screen.getAllByRole("link", { name: "配置 SKU" });
    expect(skuLinks).toHaveLength(1);
    expect(skuLinks[0]).toHaveAttribute(
      "href",
      "/workspace/products/00000000-0000-0000-0000-000000000123/skus",
    );

    fireEvent.click(
      screen.getAllByRole("button", { name: "修正后重新导入" })[0],
    );
    expect(
      await screen.findByRole("dialog", { name: "新建自有商品导入" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "开始导入" })).toBeDisabled();
  }, 10_000);

  it("maps a list 403 to capability denial and hides the create action", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json(
          {
            code: "CAPABILITY_REQUIRED",
            message: "backend capability detail must stay hidden",
          },
          { status: 403 },
        ),
      ),
    );

    renderPage();

    expect(await screen.findByText("当前账号能力不足")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "新建自有商品导入" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "重新加载" }),
    ).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain(
      "backend capability detail must stay hidden",
    );
  });

  it("does not refresh while hidden and refreshes immediately when visible again", async () => {
    let visibility: DocumentVisibilityState = "hidden";
    const originalVisibility = Object.getOwnPropertyDescriptor(
      Document.prototype,
      "visibilityState",
    );
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => visibility,
    });
    const fetcher = vi.fn(async () =>
      jsonResponse(page([item("active", "FAILED_RETRYABLE")])),
    );
    vi.stubGlobal("fetch", fetcher);

    try {
      renderPage();
      expect(await screen.findByText("商品 active")).toBeInTheDocument();
      expect(fetcher).toHaveBeenCalledTimes(1);

      fireEvent(document, new Event("visibilitychange"));
      await Promise.resolve();
      expect(fetcher).toHaveBeenCalledTimes(1);

      visibility = "visible";
      fireEvent(document, new Event("visibilitychange"));
      await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    } finally {
      if (originalVisibility) {
        Object.defineProperty(
          document,
          "visibilityState",
          originalVisibility,
        );
      } else {
        Reflect.deleteProperty(document, "visibilityState");
      }
    }
  });

  it("polls active rows after 2 seconds, backs off to 5 seconds, and stops for terminal rows", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-07-27T00:00:00Z"));
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(page([item("active-first", "QUEUED")])),
      )
      .mockResolvedValueOnce(
        jsonResponse(page([item("active-backoff", "VALIDATING")])),
      )
      .mockResolvedValue(
        jsonResponse(page([item("terminal", "SUCCEEDED")])),
      );
    vi.stubGlobal("fetch", fetcher);

    renderPage();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.getByText("商品 active-first")).toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledTimes(1);

    vi.setSystemTime(new Date("2026-07-27T00:00:30Z"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_999);
    });
    expect(fetcher).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
      await Promise.resolve();
      await Promise.resolve();
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(fetcher).toHaveBeenCalledTimes(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(4_999);
    });
    expect(fetcher).toHaveBeenCalledTimes(2);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
      await Promise.resolve();
      await Promise.resolve();
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(fetcher).toHaveBeenCalledTimes(3);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(fetcher).toHaveBeenCalledTimes(3);
  });

  it("keeps wall-clock backoff after a hidden pause and one immediate visible refresh", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-07-27T00:00:00Z"));
    let visibility: DocumentVisibilityState = "visible";
    const originalVisibility = Object.getOwnPropertyDescriptor(
      Document.prototype,
      "visibilityState",
    );
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => visibility,
    });
    const fetcher = vi.fn(async () =>
      jsonResponse(page([item("active-wall-clock", "VALIDATING")])),
    );
    vi.stubGlobal("fetch", fetcher);

    try {
      renderPage();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(fetcher).toHaveBeenCalledTimes(1);

      vi.setSystemTime(new Date("2026-07-27T00:00:30Z"));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000);
        await Promise.resolve();
        await Promise.resolve();
      });
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(fetcher).toHaveBeenCalledTimes(2);

      visibility = "hidden";
      fireEvent(document, new Event("visibilitychange"));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5_000);
      });
      expect(fetcher).toHaveBeenCalledTimes(2);

      visibility = "visible";
      fireEvent(document, new Event("visibilitychange"));
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(fetcher).toHaveBeenCalledTimes(3);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000);
      });
      expect(fetcher).toHaveBeenCalledTimes(3);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_999);
      });
      expect(fetcher).toHaveBeenCalledTimes(3);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1);
      });
      expect(fetcher).toHaveBeenCalledTimes(4);
    } finally {
      if (originalVisibility) {
        Object.defineProperty(
          document,
          "visibilityState",
          originalVisibility,
        );
      } else {
        Reflect.deleteProperty(document, "visibilityState");
      }
    }
  });

  it("opens import audit with the job id instead of a product or upload identity", async () => {
    const importJobId = "00000000-0000-0000-0000-000000000777";
    const requestedUrls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        requestedUrls.push(String(input));
        const url = new URL(String(input), "http://app.test");
        if (url.pathname === "/api/v1/audit-events") {
          return jsonResponse({ items: [], next_cursor: null });
        }
        return jsonResponse(page([item(importJobId, "SUCCEEDED")]));
      }),
    );
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", {
        name: `查看审计 商品 ${importJobId}`,
      }),
    );
    await waitFor(() =>
      expect(
        requestedUrls.some(
          (value) =>
            new URL(value, "http://app.test").pathname ===
            "/api/v1/audit-events",
        ),
      ).toBe(true),
    );
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    expect(
      await screen.findByText(`审计记录 · 商品 ${importJobId}`),
    ).toBeVisible();
    const auditUrl = new URL(requestedUrls.at(-1)!, "http://app.test");
    expect(auditUrl.pathname).toBe("/api/v1/audit-events");
    expect(auditUrl.searchParams.get("entity_type")).toBe("import_job");
    expect(auditUrl.searchParams.get("entity_id")).toBe(importJobId);
  });
});
