import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { PropsWithChildren } from "react";
import { Link, MemoryRouter } from "react-router-dom";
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

  function Wrapper({ children }: PropsWithChildren) {
    return (
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/products/product-999/skus"]}>
          {children}
          <Link to="/imports">离开 SKU 页面</Link>
        </MemoryRouter>
      </QueryClientProvider>
    );
  }

  return render(<ProductSkusPage productId="product-999" />, {
    wrapper: Wrapper,
  });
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
    renderPage();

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

    const beforeUnload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(beforeUnload);
    expect(beforeUnload.defaultPrevented).toBe(true);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    expect(
      fireEvent.click(screen.getByRole("link", { name: "离开 SKU 页面" })),
    ).toBe(false);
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
    expect(screen.getByText("生命周期：BLOCKED")).toBeInTheDocument();
    expect(screen.getByText("缺少已确认快照")).toBeInTheDocument();
    expect(screen.getByText("SKU_IDENTITY_REVIEW_REQUIRED")).toBeInTheDocument();
    expect(screen.getByText("SKU_LIFECYCLE_BLOCKED")).toBeInTheDocument();
    expect(screen.getByText("SNAPSHOT_NOT_CONFIRMED")).toBeInTheDocument();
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
});
