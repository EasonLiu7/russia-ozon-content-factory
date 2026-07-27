import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  createMemoryRouter,
  RouterProvider,
  useNavigate,
} from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ProductSkusPage } from "./ProductSkusPage";
import type {
  ImageQuantities,
  ProductSku,
  ProductSkuListResponse,
} from "./types";

const ZERO_QUANTITIES: ImageQuantities = {
  main: 0,
  scene: 0,
  benefit: 0,
  dimension: 0,
  usage: 0,
  package: 0,
  comparison: 0,
};

const nativeGetComputedStyle = window.getComputedStyle.bind(window);

class ResizeObserverStub {
  disconnect() {}
  observe() {}
  unobserve() {}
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

function sku(
  index: number,
  overrides: Partial<ProductSku> = {},
): ProductSku {
  return {
    sku_id: `00000000-0000-0000-0000-${String(index).padStart(12, "0")}`,
    supplier_sku_id: `supplier-sku-${index}`,
    supplier_sku_name_zh: `测试 SKU ${index}`,
    attributes: [
      { name: "颜色", value: index % 2 === 0 ? "红色" : "蓝色" },
      { name: "尺寸", value: index % 3 === 0 ? "大号" : "小号" },
    ],
    lifecycle_status: "ACTIVE",
    identity_needs_review: false,
    has_confirmed_snapshot: true,
    version: 1,
    selection_status: "PENDING",
    quantities: ZERO_QUANTITIES,
    insufficient_reason: null,
    requires_revalidation: false,
    blockers: [],
    dimension_evidence_status: "NOT_REQUIRED",
    ...overrides,
  };
}

function response(skus: readonly ProductSku[]): ProductSkuListResponse {
  return {
    product_id: "00000000-0000-0000-0000-000000000999",
    skus,
  };
}

function jsonResponse(value: unknown): Response {
  return Response.json(value, { status: 200 });
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { gcTime: Infinity, retry: false },
    },
  });

  function ProductHarness() {
    const navigate = useNavigate();
    return (
      <>
        <ProductSkusPage productId="product-999" />
        <button onClick={() => void navigate("/imports")} type="button">
          程序化离开 SKU 页面
        </button>
      </>
    );
  }

  const router = createMemoryRouter(
    [
      { element: <ProductHarness />, path: "/products/:productId/skus" },
      { element: <h1>资料导入目标页</h1>, path: "/imports" },
    ],
    {
      initialEntries: ["/imports", "/products/product-999/skus"],
      initialIndex: 1,
    },
  );

  return {
    ...render(
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    ),
    router,
  };
}

function dispatchBeforeUnload() {
  const event = new Event("beforeunload", {
    cancelable: true,
  }) as BeforeUnloadEvent;
  let assignedReturnValue: unknown;
  Object.defineProperty(event, "returnValue", {
    configurable: true,
    get: () => assignedReturnValue,
    set: (value) => {
      assignedReturnValue = value;
    },
  });
  window.dispatchEvent(event);
  return { assignedReturnValue, event };
}

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);
  vi.stubGlobal("matchMedia", vi.fn(matchMediaStub));
  vi.spyOn(window, "getComputedStyle").mockImplementation((element) =>
    nativeGetComputedStyle(element),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("ProductSkusPage", () => {
  it("reads at most 500 rows, filters attributes, paginates, and selects only matched results", async () => {
    const allSkus = Array.from({ length: 500 }, (_, index) => sku(index + 1));
    const fetcher = vi.fn(async () => jsonResponse(response(allSkus)));
    vi.stubGlobal("fetch", fetcher);
    renderPage();

    expect(await screen.findByText("测试 SKU 1")).toBeInTheDocument();
    expect(screen.queryByText("测试 SKU 21")).not.toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledWith(
      "/api/v1/products/product-999/skus",
      expect.objectContaining({ credentials: "include" }),
    );

    fireEvent.change(screen.getByLabelText("按 SKU 属性筛选"), {
      target: { value: "红色" },
    });
    expect(screen.getByText("筛选命中 250 条")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "全选筛选结果" }));
    expect(screen.getByText("已选 250 条")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("按 SKU 属性筛选"), {
      target: { value: "蓝色" },
    });
    expect(screen.getByText("筛选命中 250 条")).toBeInTheDocument();
    expect(screen.getByText("已选 250 条")).toBeInTheDocument();

    fireEvent.click(screen.getByTitle("2"));
    expect(screen.getByText("测试 SKU 41")).toBeInTheDocument();
    expect(screen.queryByText("测试 SKU 1")).not.toBeInTheDocument();
  }, 15_000);

  it("keeps drafts local, zeroes disabled quantities, and prompts before leaving", async () => {
    const fetcher = vi.fn(async () =>
      jsonResponse(
        response([
          sku(1, {
            selection_status: "NOT_SELECTED",
            quantities: { ...ZERO_QUANTITIES, main: 7 },
          }),
        ]),
      ),
    );
    vi.stubGlobal("fetch", fetcher);
    const user = userEvent.setup();
    const { router } = renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "配置 测试 SKU 1" }),
    );
    const drawer = screen.getByRole("dialog", { name: "配置测试 SKU 1" });
    const mainQuantity = within(drawer).getByLabelText("主图数量");
    expect(mainQuantity).toBeDisabled();
    expect(mainQuantity).toHaveValue("0");

    fireEvent.click(within(drawer).getByLabelText("需要制作"));
    await user.clear(mainQuantity);
    await user.type(mainQuantity, "2");
    expect(fetcher).toHaveBeenCalledTimes(1);

    const { assignedReturnValue, event: beforeUnload } =
      dispatchBeforeUnload();
    expect(beforeUnload.defaultPrevented).toBe(true);
    expect(assignedReturnValue).toBe(true);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);

    await act(async () => {
      await router.navigate(-1);
    });
    await waitFor(() => expect(confirm).toHaveBeenCalledTimes(1));
    expect(router.state.location.pathname).toBe(
      "/products/product-999/skus",
    );
    expect(screen.getByText("有未保存的 SKU 草稿")).toBeInTheDocument();
    expect(mainQuantity).toHaveValue("2");

    fireEvent.click(
      screen.getByRole("button", { name: "程序化离开 SKU 页面" }),
    );
    await waitFor(() => expect(confirm).toHaveBeenCalledTimes(2));
    expect(router.state.location.pathname).toBe(
      "/products/product-999/skus",
    );
    expect(screen.getByText("有未保存的 SKU 草稿")).toBeInTheDocument();
    expect(mainQuantity).toHaveValue("2");
    expect(confirm).toHaveBeenCalledWith(
      "当前有未保存的 SKU 草稿，确定离开吗？",
    );

    fireEvent.click(within(drawer).getByRole("button", { name: "完成编辑" }));
    expect(screen.getByText("有未保存的 SKU 草稿")).toBeInTheDocument();
  });

  it("shows all authoritative blockers and dimension evidence guidance without saving", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          response([
            sku(2, {
              lifecycle_status: "BLOCKED",
              identity_needs_review: true,
              has_confirmed_snapshot: false,
              selection_status: "SELECTED",
              quantities: { ...ZERO_QUANTITIES, main: 1, dimension: 1 },
              requires_revalidation: true,
              blockers: [
                "SKU_IDENTITY_REVIEW_REQUIRED",
                "SKU_LIFECYCLE_BLOCKED",
                "SNAPSHOT_NOT_CONFIRMED",
              ],
              dimension_evidence_status: "REVALIDATION_REQUIRED",
            }),
          ]),
        ),
      ),
    );
    renderPage();

    expect(await screen.findByText("身份待复核")).toBeInTheDocument();
    expect(screen.getByText("生命周期：未知生命周期状态")).toBeInTheDocument();
    expect(screen.getByText("缺少已确认快照")).toBeInTheDocument();
    expect(screen.getByText("SKU 身份需要人工复核")).toBeInTheDocument();
    expect(screen.getByText("SKU 当前生命周期不允许制作")).toBeInTheDocument();
    expect(
      screen.getByText("缺少可用于制作的已确认快照"),
    ).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(
      /BLOCKED|SKU_IDENTITY_REVIEW_REQUIRED|SKU_LIFECYCLE_BLOCKED|SNAPSHOT_NOT_CONFIRMED/u,
    );
    expect(screen.getByText("版本 1")).toBeInTheDocument();
    expect(
      screen.getByText(
        "主图 1 · 场景图 0 · 卖点图 0 · 尺寸图 1 · 使用图 0 · 包装清单图 0 · 对比图 0",
      ),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "配置 测试 SKU 2" }));
    expect(
      screen.getByText("尺寸图缺少当前证据，提交时仍将由服务端权威校验"),
    ).toBeInTheDocument();
  });

  it("renders stable Chinese fallbacks for future lifecycle, selection, and blocker codes", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          response([
            sku(3, {
              lifecycle_status: "FUTURE_LIFECYCLE",
              selection_status:
                "FUTURE_SELECTION" as ProductSku["selection_status"],
              blockers: ["FUTURE_INTERNAL_BLOCKER"],
            }),
          ]),
        ),
      ),
    );
    renderPage();

    expect(
      await screen.findByText("生命周期：未知生命周期状态"),
    ).toBeInTheDocument();
    expect(screen.getByText("制作状态：未知制作状态")).toBeInTheDocument();
    expect(screen.getByText("未知制作阻塞原因")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(
      /FUTURE_LIFECYCLE|FUTURE_SELECTION|FUTURE_INTERNAL_BLOCKER/u,
    );
  });

  it("uses a stable Chinese error without exposing backend details", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json(
          {
            code: "REQUEST_FAILED",
            message: "stack SQL https://private/object-key",
          },
          { status: 500 },
        ),
      ),
    );

    renderPage();

    expect(
      await screen.findByText("SKU 数据暂时无法加载，请稍后重试"),
    ).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(
      /stack|SQL|https:\/\/private|object-key/u,
    );
    expect(screen.getByRole("button", { name: "重新加载" })).toBeInTheDocument();
  });

  it("saves one local draft with its own version and invalidates only the product SKU query", async () => {
    const initial = sku(4);
    const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "PATCH") {
        return jsonResponse({
          version: 2,
          selection_status: "SELECTED",
          quantities: { ...ZERO_QUANTITIES, main: 2 },
          insufficient_reason: null,
          requires_revalidation: false,
          blockers: [],
          dimension_evidence_status: "NOT_REQUIRED",
          quantities_cleared: false,
        });
      }
      return jsonResponse(response([initial]));
    });
    vi.stubGlobal("fetch", fetcher);
    const user = userEvent.setup();
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "配置 测试 SKU 4" }));
    const drawer = screen.getByRole("dialog", { name: "配置测试 SKU 4" });
    fireEvent.click(within(drawer).getByLabelText("需要制作"));
    const main = within(drawer).getByLabelText("主图数量");
    await user.clear(main);
    await user.type(main, "2");
    fireEvent.click(within(drawer).getByRole("button", { name: "保存此 SKU" }));

    await waitFor(() =>
      expect(fetcher).toHaveBeenCalledWith(
        `/api/v1/skus/${initial.sku_id}/production-config`,
        expect.objectContaining({
          method: "PATCH",
          credentials: "include",
          headers: expect.any(Headers),
          signal: expect.any(AbortSignal),
        }),
      ),
    );
    const patchCall = fetcher.mock.calls.find(([, init]) => init?.method === "PATCH");
    expect(new Headers(patchCall?.[1]?.headers).get("Idempotency-Key")).toBeTruthy();
    expect(JSON.parse(String(patchCall?.[1]?.body))).toMatchObject({
      expected_version: 1,
      selection_status: "SELECTED",
      quantities: { main: 2 },
    });
    await waitFor(() =>
      expect(screen.queryByText("有未保存的 SKU 草稿")).not.toBeInTheDocument(),
    );
  });

  it("keeps the local draft on 409, performs authoritative GET, and requires explicit conflict resolution", async () => {
    const initial = sku(5);
    const authoritative = sku(5, {
      version: 7,
      selection_status: "NOT_SELECTED",
    });
    let getCount = 0;
    const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "PATCH") {
        return Response.json(
          {
            code: "SKU_CONFIG_VERSION_CONFLICT",
            message: "SKU 制作配置版本已变化",
            current_version: 6,
          },
          {
            status: 409,
            headers: { "X-Request-ID": "conflict-request-id" },
          },
        );
      }
      getCount += 1;
      return jsonResponse(response([getCount === 1 ? initial : authoritative]));
    });
    vi.stubGlobal("fetch", fetcher);
    const user = userEvent.setup();
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "配置 测试 SKU 5" }));
    const editor = screen.getByRole("dialog", { name: "配置测试 SKU 5" });
    fireEvent.click(within(editor).getByLabelText("需要制作"));
    const main = within(editor).getByLabelText("主图数量");
    await user.clear(main);
    await user.type(main, "1");
    const save = within(editor).getByRole("button", { name: "保存此 SKU" });
    expect(save).toBeEnabled();
    fireEvent.click(save);
    await waitFor(() =>
      expect(fetcher.mock.calls.some(([, init]) => init?.method === "PATCH")).toBe(true),
    );
    await waitFor(() => expect(getCount).toBe(2));

    await screen.findByText("SKU 配置并发冲突");
    const conflict = screen.getByRole("dialog", { name: "SKU 配置并发冲突" });
    expect(within(conflict).getByText("冲突提示版本 6；权威读取版本 7")).toBeInTheDocument();
    expect(screen.getByText("有未保存的 SKU 草稿")).toBeInTheDocument();
    expect(getCount).toBe(2);
    fireEvent.click(within(conflict).getByRole("button", { name: "使用服务器值" }));
    await waitFor(() =>
      expect(screen.queryByText("有未保存的 SKU 草稿")).not.toBeInTheDocument(),
    );
  });
});
