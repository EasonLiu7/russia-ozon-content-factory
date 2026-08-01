import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  configure,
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
} from "react-router";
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
configure({ asyncUtilTimeout: 5_000 });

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
      { name_zh: "颜色", value_zh: index % 2 === 0 ? "红色" : "蓝色" },
      { name_zh: "尺寸", value_zh: index % 3 === 0 ? "大号" : "小号" },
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
  cleanup();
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
    expect(screen.getAllByText("颜色：蓝色；尺寸：小号")).not.toHaveLength(0);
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
  }, 25_000);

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
  }, 30_000);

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
  }, 30_000);

  it("keeps a single unknown write separate from failure and replays only its original idempotency identity", async () => {
    const initial = sku(6);
    let patchAttempts = 0;
    const patchKeys: string[] = [];
    const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "PATCH") {
        patchAttempts += 1;
        patchKeys.push(new Headers(init.headers).get("Idempotency-Key") ?? "");
        if (patchAttempts <= 3) {
          throw new TypeError("response lost after send");
        }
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

    fireEvent.click(await screen.findByRole("button", { name: "配置 测试 SKU 6" }));
    const drawer = screen.getByRole("dialog", { name: "配置测试 SKU 6" });
    fireEvent.click(within(drawer).getByLabelText("需要制作"));
    const main = within(drawer).getByLabelText("主图数量");
    await user.clear(main);
    await user.type(main, "2");
    fireEvent.click(within(drawer).getByRole("button", { name: "保存此 SKU" }));

    expect(
      await screen.findByText("本次保存结果待确认，不能作为普通失败重新提交"),
    ).toBeInTheDocument();
    expect(patchKeys).toHaveLength(2);
    expect(new Set(patchKeys).size).toBe(1);
    expect(screen.queryByText(/保存失败/u)).not.toBeInTheDocument();
    const lockedSingleAction = screen.getByRole("button", {
      name: "配置 测试 SKU 6",
    });
    expect(lockedSingleAction).toBeDisabled();
    fireEvent.click(lockedSingleAction);
    expect(
      screen.queryByRole("dialog", { name: "配置测试 SKU 6" }),
    ).not.toBeInTheDocument();
    expect(patchKeys).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "全选筛选结果" }));
    const lockedOrdinaryBatchSave = screen.getByRole("button", {
      name: "保存已选草稿",
    });
    expect(lockedOrdinaryBatchSave).toBeDisabled();
    fireEvent.click(lockedOrdinaryBatchSave);
    expect(
      fetcher.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "使用原请求继续确认" }));

    await waitFor(() => expect(patchKeys).toHaveLength(4));
    expect(new Set(patchKeys).size).toBe(1);
    await waitFor(() =>
      expect(screen.queryByText("有未保存的 SKU 草稿")).not.toBeInTheDocument(),
    );
  }, 30_000);

  it("keeps a newer local draft after the original single-write identity is confirmed", async () => {
    const initial = sku(12);
    const patchKeys: string[] = [];
    const rejections: Array<(reason?: unknown) => void> = [];
    const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "PATCH") {
        patchKeys.push(new Headers(init.headers).get("Idempotency-Key") ?? "");
        if (patchKeys.length <= 2) {
          return await new Promise<Response>((_resolve, reject) => {
            rejections.push(reject);
          });
        }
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

    fireEvent.click(
      await screen.findByRole("button", { name: "配置 测试 SKU 12" }),
    );
    const drawer = screen.getByRole("dialog", { name: "配置测试 SKU 12" });
    fireEvent.click(within(drawer).getByLabelText("需要制作"));
    const main = within(drawer).getByLabelText("主图数量");
    await user.clear(main);
    await user.type(main, "2");
    fireEvent.click(within(drawer).getByRole("button", { name: "保存此 SKU" }));

    await waitFor(() => expect(rejections).toHaveLength(1));
    await user.clear(main);
    await user.type(main, "3");
    rejections[0](new TypeError("response lost after send"));
    await waitFor(() => expect(rejections).toHaveLength(2));
    rejections[1](new TypeError("response lost after send"));

    await screen.findByText(
      "本次保存结果待确认，不能作为普通失败重新提交",
    );
    expect(
      screen.getByRole("button", { name: "配置 测试 SKU 12" }),
    ).toBeDisabled();
    fireEvent.click(
      screen.getByRole("button", { name: "使用原请求继续确认" }),
    );

    await waitFor(() => expect(patchKeys).toHaveLength(3));
    expect(new Set(patchKeys).size).toBe(1);
    await waitFor(() =>
      expect(
        screen.queryByText("本次保存结果待确认，不能作为普通失败重新提交"),
      ).not.toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "配置 测试 SKU 12" }));
    expect(
      within(screen.getByRole("dialog", { name: "配置测试 SKU 12" }))
        .getByLabelText("主图数量"),
    ).toHaveValue("3");
  }, 15_000);

  it("closes the real batch HTTP boundary with per-item versions, partial success, safe reasons, and multiple conflict entries", async () => {
    const initial = [sku(7), sku(8), sku(9), sku(10)];
    let postAttempts = 0;
    const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") {
        postAttempts += 1;
        if (postAttempts > 1) {
          return jsonResponse({
            items: [
              {
                sku_id: initial[3].sku_id,
                status: "SUCCEEDED",
                result: {
                  version: 2,
                  selection_status: "SELECTED",
                  quantities: { ...ZERO_QUANTITIES, main: 2 },
                  insufficient_reason: null,
                  requires_revalidation: false,
                  blockers: [],
                  dimension_evidence_status: "NOT_REQUIRED",
                  quantities_cleared: false,
                },
                error_code: null,
                current_version: null,
              },
            ],
          });
        }
        return jsonResponse({
          items: [
            {
              sku_id: initial[0].sku_id,
              status: "SUCCEEDED",
              result: {
                version: 2,
                selection_status: "SELECTED",
                quantities: { ...ZERO_QUANTITIES, main: 2 },
                insufficient_reason: null,
                requires_revalidation: false,
                blockers: [],
                dimension_evidence_status: "NOT_REQUIRED",
                quantities_cleared: false,
              },
              error_code: null,
              current_version: null,
            },
            {
              sku_id: initial[1].sku_id,
              status: "FAILED",
              result: null,
              error_code: "SKU_CONFIG_VERSION_CONFLICT",
              current_version: 4,
            },
            {
              sku_id: initial[2].sku_id,
              status: "FAILED",
              result: null,
              error_code: "SKU_CONFIG_VERSION_CONFLICT",
              current_version: 5,
            },
            {
              sku_id: initial[3].sku_id,
              status: "FAILED",
              result: null,
              error_code: "SKU_CONFIG_QUANTITY_INVALID",
              current_version: null,
            },
          ],
        });
      }
      return jsonResponse(response(initial));
    });
    vi.stubGlobal("fetch", fetcher);
    const user = userEvent.setup();
    renderPage();

    await screen.findByText("测试 SKU 7");
    for (const entry of initial) {
      fireEvent.click(
        screen.getByRole("button", {
          name: `配置 ${entry.supplier_sku_name_zh}`,
        }),
      );
      const drawer = screen.getByRole("dialog", {
        name: `配置${entry.supplier_sku_name_zh}`,
      });
      fireEvent.click(within(drawer).getByLabelText("需要制作"));
      const main = within(drawer).getByLabelText("主图数量");
      await user.clear(main);
      await user.type(main, "2");
      fireEvent.click(within(drawer).getByRole("button", { name: "完成编辑" }));
    }
    fireEvent.click(screen.getByRole("button", { name: "全选筛选结果" }));
    fireEvent.click(screen.getByRole("button", { name: "保存已选草稿" }));

    await waitFor(() =>
      expect(fetcher).toHaveBeenCalledWith(
        "/api/v1/skus/batch-production-config",
        expect.objectContaining({
          method: "POST",
          signal: expect.any(AbortSignal),
          headers: expect.any(Headers),
        }),
      ),
    );
    const postCall = fetcher.mock.calls.find(([, init]) => init?.method === "POST");
    expect(new Headers(postCall?.[1]?.headers).get("Idempotency-Key")).toBeTruthy();
    expect(JSON.parse(String(postCall?.[1]?.body))).toEqual({
      items: initial.map((entry) => ({
        sku_id: entry.sku_id,
        expected_version: 1,
        selection_status: "SELECTED",
        quantities: { ...ZERO_QUANTITIES, main: 2 },
        insufficient_reason: null,
      })),
    });
    expect(
      await screen.findByText(
        "分组顺序保存结果：成功 1，失败 3，结果待确认 0，未提交 0。各组独立处理，不保证跨组原子成功。",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("测试 SKU 8：配置版本已变化，请逐项处理")).toBeInTheDocument();
    expect(screen.getByText("测试 SKU 9：配置版本已变化，请逐项处理")).toBeInTheDocument();
    expect(screen.getByText("测试 SKU 10：图片数量不符合规则")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "处理冲突 测试 SKU 8" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "处理冲突 测试 SKU 9" }),
    ).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(
      /SKU_CONFIG_VERSION_CONFLICT|SKU_CONFIG_QUANTITY_INVALID/u,
    );
    expect(screen.getByText("有未保存的 SKU 草稿")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "配置 测试 SKU 10" }));
    const failedDraftDrawer = screen.getByRole("dialog", {
      name: "配置测试 SKU 10",
    });
    const failedDraftMain =
      within(failedDraftDrawer).getByLabelText("主图数量");
    await user.clear(failedDraftMain);
    await user.type(failedDraftMain, "4");
    fireEvent.click(
      within(failedDraftDrawer).getByRole("button", { name: "完成编辑" }),
    );

    fireEvent.click(screen.getByRole("button", { name: "仅重试失败项" }));

    expect(
      await screen.findByText(
        "分组顺序保存结果：成功 2，失败 2，结果待确认 0，未提交 0。各组独立处理，不保证跨组原子成功。",
      ),
    ).toBeInTheDocument();
    expect(postAttempts).toBe(2);
    const retryPostCall = fetcher.mock.calls
      .filter(([, init]) => init?.method === "POST")
      .at(-1);
    expect(JSON.parse(String(retryPostCall?.[1]?.body))).toEqual({
      items: [
        {
          sku_id: initial[3].sku_id,
          expected_version: 1,
          selection_status: "SELECTED",
          quantities: { ...ZERO_QUANTITIES, main: 4 },
          insufficient_reason: null,
        },
      ],
    });
    expect(
      screen.getByRole("button", { name: "处理冲突 测试 SKU 8" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "处理冲突 测试 SKU 9" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("测试 SKU 10：图片数量不符合规则"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "仅重试失败项" }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "配置 测试 SKU 7" }));
    const succeededDrawer = screen.getByRole("dialog", { name: "配置测试 SKU 7" });
    expect(within(succeededDrawer).getByLabelText("主图数量")).toHaveValue("0");
    fireEvent.click(
      within(succeededDrawer).getByRole("button", { name: "完成编辑" }),
    );

    fireEvent.click(screen.getByRole("button", { name: "配置 测试 SKU 10" }));
    const retriedDrawer = screen.getByRole("dialog", { name: "配置测试 SKU 10" });
    expect(within(retriedDrawer).getByLabelText("主图数量")).toHaveValue("0");
  }, 60_000);

  it("replays an unknown real batch POST only with its original key and never offers ordinary failed-item retry", async () => {
    const initial = sku(11);
    const unaffected = sku(13);
    let postAttempts = 0;
    const postKeys: string[] = [];
    const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") {
        postAttempts += 1;
        postKeys.push(new Headers(init.headers).get("Idempotency-Key") ?? "");
        if (postAttempts <= 3) {
          throw new TypeError("response lost after send");
        }
        return jsonResponse({
          items: [
            {
              sku_id: initial.sku_id,
              status: "SUCCEEDED",
              result: null,
              error_code: null,
              current_version: null,
            },
          ],
        });
      }
      return jsonResponse(response([initial, unaffected]));
    });
    vi.stubGlobal("fetch", fetcher);
    renderPage();

    await screen.findByText("测试 SKU 11");
    fireEvent.click(screen.getByRole("button", { name: "配置 测试 SKU 11" }));
    const drawer = screen.getByRole("dialog", { name: "配置测试 SKU 11" });
    fireEvent.click(within(drawer).getByLabelText("需要制作"));
    fireEvent.change(within(drawer).getByLabelText("主图数量"), {
      target: { value: "1" },
    });
    fireEvent.click(within(drawer).getByRole("button", { name: "完成编辑" }));
    fireEvent.click(screen.getByRole("button", { name: "全选筛选结果" }));
    fireEvent.click(screen.getByRole("button", { name: "保存已选草稿" }));

    expect(
      await screen.findByText(
        "分组顺序保存结果：成功 0，失败 0，结果待确认 1，未提交 0。各组独立处理，不保证跨组原子成功。",
      ),
    ).toBeInTheDocument();
    expect(postKeys).toHaveLength(2);
    expect(new Set(postKeys).size).toBe(1);
    expect(
      screen.queryByRole("button", { name: "仅重试失败项" }),
    ).not.toBeInTheDocument();
    const lockedBatchAction = screen.getByRole("button", {
      name: "配置 测试 SKU 11",
    });
    const ordinaryBatchSave = screen.getByRole("button", {
      name: "保存已选草稿",
    });
    expect(lockedBatchAction).toBeDisabled();
    expect(ordinaryBatchSave).toBeDisabled();
    const unaffectedAction = screen.getByRole("button", {
      name: "配置 测试 SKU 13",
    });
    expect(unaffectedAction).toBeEnabled();
    fireEvent.click(unaffectedAction);
    const unaffectedDrawer = screen.getByRole("dialog", {
      name: "配置测试 SKU 13",
    });
    fireEvent.click(within(unaffectedDrawer).getByLabelText("需要制作"));
    fireEvent.click(
      within(unaffectedDrawer).getByRole("button", { name: "完成编辑" }),
    );
    expect(ordinaryBatchSave).toBeDisabled();
    fireEvent.click(ordinaryBatchSave);
    expect(postKeys).toHaveLength(2);

    fireEvent.click(
      screen.getByRole("button", { name: "使用原请求继续确认待确认分组" }),
    );

    await waitFor(() => expect(postKeys).toHaveLength(4));
    expect(new Set(postKeys).size).toBe(1);
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "配置 测试 SKU 11" }),
      ).toBeEnabled(),
    );
    expect(screen.getByText("有未保存的 SKU 草稿")).toBeInTheDocument();
  }, 60_000);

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
  }, 30_000);

  it("opens production audit with the sku id and the fixed sku production context", async () => {
    const auditedSku = sku(7);
    const requestedUrls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        requestedUrls.push(String(input));
        const url = new URL(String(input), "http://app.test");
        if (url.pathname === "/api/v1/audit-events") {
          return jsonResponse({ items: [], next_cursor: null });
        }
        return jsonResponse(response([auditedSku]));
      }),
    );
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "查看审计 测试 SKU 7" }),
    );
    expect(
      await screen.findByRole("dialog", {
        name: "审计记录 · 测试 SKU 7",
      }),
    ).toBeInTheDocument();
    const auditUrl = new URL(requestedUrls.at(-1)!, "http://app.test");
    expect(auditUrl.pathname).toBe("/api/v1/audit-events");
    expect(auditUrl.searchParams.get("entity_type")).toBe(
      "sku_production_config",
    );
    expect(auditUrl.searchParams.get("entity_id")).toBe(auditedSku.sku_id);
  });
});
