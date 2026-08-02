import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import {
  createMemoryRouter,
  MemoryRouter,
  RouterProvider,
} from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";

const nativeGetComputedStyle = window.getComputedStyle.bind(window);

function installMatchMedia() {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      addEventListener: vi.fn(),
      addListener: vi.fn(),
      dispatchEvent: vi.fn(),
      matches: false,
      media: query,
      onchange: null,
      removeEventListener: vi.fn(),
      removeListener: vi.fn(),
    })),
  );
}

function renderApp(route: string) {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  });
  const router = createMemoryRouter(
    [{ element: <App />, path: "*" }],
    { initialEntries: [route] },
  );

  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

function renderAppWithMemoryRouter(route: string) {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  });

  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[route]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function authenticatedUser(capabilities: string[]) {
  return {
    account_id: "8f776865-fffb-466e-97b6-b710781e66c1",
    email: "owner@example.com",
    roles: ["operator"],
    capabilities,
    default_organization_id: "00000000-0000-0000-0000-000000000101",
    organizations: [
      {
        id: "00000000-0000-0000-0000-000000000101",
        name: "光序测试组织",
        slug: "guangxu-internal",
        role: "owner",
        capabilities,
        business_spaces: [
          {
            id: "00000000-0000-0000-0000-000000000102",
            name: "俄罗斯 / Ozon",
            slug: "ru-ozon",
            platform_code: "OZON",
          },
        ],
      },
    ],
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("App", () => {
  it("routes the ops channel root to the protected operations console", async () => {
    installMatchMedia();
    vi.stubEnv("VITE_APP_CHANNEL", "ops");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          account_id: "8f776865-fffb-466e-97b6-b710781e66c1",
          email: "ops@yesri.fun",
          roles: [],
          capabilities: ["ops:access"],
          organizations: [],
          default_organization_id: null,
        }),
      ),
    );

    renderAppWithMemoryRouter("/");

    expect(
      await screen.findByRole(
        "heading",
        { name: "OPS 运行控制台" },
        { timeout: 5_000 },
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", {
        name: "把跨境商品运营，从重复劳动变成可控流水线",
      }),
    ).not.toBeInTheDocument();
  });

  it("exposes the sourcing product requirement through the protected ops navigation", async () => {
    installMatchMedia();
    vi.stubEnv("VITE_APP_CHANNEL", "ops");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          account_id: "8f776865-fffb-466e-97b6-b710781e66c1",
          email: "ops@yesri.fun",
          roles: [],
          capabilities: ["ops:access"],
          organizations: [],
          default_organization_id: null,
        }),
      ),
    );

    renderAppWithMemoryRouter("/ops/product-requirements/sourcing");

    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "选品与采集：完整产品与开发需求",
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "选品与采集流程" })).toHaveClass(
      "active",
    );
  });

  it("exposes candidate and master product requirements through the protected ops navigation", async () => {
    installMatchMedia();
    vi.stubEnv("VITE_APP_CHANNEL", "ops");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          account_id: "8f776865-fffb-466e-97b6-b710781e66c1",
          email: "ops@yesri.fun",
          roles: [],
          capabilities: ["ops:access"],
          organizations: [],
          default_organization_id: null,
        }),
      ),
    );

    renderAppWithMemoryRouter("/ops/product-requirements/candidate-products");

    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "候选商品与标准商品：完整产品与开发需求",
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "商品生产与发布流程" })).toHaveClass(
      "active",
    );
  });

  it("denies the ops console to an authenticated account without ops access", async () => {
    vi.stubEnv("VITE_APP_CHANNEL", "ops");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          account_id: "8f776865-fffb-466e-97b6-b710781e66c1",
          email: "ordinary@example.com",
          roles: ["operator"],
          capabilities: [],
          organizations: [],
          default_organization_id: null,
        }),
      ),
    );

    renderApp("/ops");

    expect(
      await screen.findByText("当前账号没有 OPS 管理权限"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "OPS 运行控制台" }),
    ).not.toBeInTheDocument();
  });

  it("renders the public root without probing the private session", () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);

    renderAppWithMemoryRouter("/");

    expect(
      screen.getByRole("heading", {
        name: "把跨境商品运营，从重复劳动变成可控流水线",
      }),
    ).toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("maps the public login route without probing the session", async () => {
    installMatchMedia();
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);

    renderApp("/login");

    expect(
      await screen.findByRole("heading", { name: "登录光序 ERP" }),
    ).toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("renders a Chinese 404 for an unknown route without probing the session", () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);

    renderApp("/future-erp-page");

    expect(screen.getByRole("heading", { name: "页面未找到" })).toBeInTheDocument();
    expect(
      screen.getByText("请检查地址，或返回自有商品导入页面。"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "返回自有商品导入" }),
    ).toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("protects the imports route with the existing session endpoint", async () => {
    installMatchMedia();
    vi.stubGlobal(
      "getComputedStyle",
      vi.fn((element: Element) => nativeGetComputedStyle(element)),
    );
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    const fetcher = vi.fn(async (input: RequestInfo | URL) =>
      String(input) === "/api/v1/auth/me"
        ? Response.json(authenticatedUser(["import:create"]))
        : Response.json({ items: [], next_cursor: null }),
    );
    vi.stubGlobal("fetch", fetcher);

    renderApp("/o/guangxu-internal/w/ru-ozon/imports");

    expect(
      await screen.findByRole(
        "heading",
        { name: "自有商品导入" },
        { timeout: 4_000 },
      ),
    ).toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledWith(
      "/api/v1/auth/me",
      expect.objectContaining({ credentials: "include" }),
    );
    expect(fetcher).toHaveBeenCalledWith(
      "/api/v1/imports?limit=20",
      expect.objectContaining({ credentials: "include" }),
    );
  }, 10_000);

  it("maps the protected product SKU route with its entity identifier", async () => {
    installMatchMedia();
    vi.stubGlobal(
      "getComputedStyle",
      vi.fn((element: Element) => nativeGetComputedStyle(element)),
    );
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    const productId = "bfd520c0-56cc-46e2-8934-8a4e3f6fd30e";
    const fetcher = vi.fn(async (input: RequestInfo | URL) =>
      String(input) === "/api/v1/auth/me"
        ? Response.json(authenticatedUser(["product:read", "sku:configure"]))
        : Response.json({
            product_id: productId,
            skus: [
              {
                sku_id: "9f937d0f-06cc-45ae-bcc9-9841a4b22cd7",
                supplier_sku_id: "supplier-sku-1",
                supplier_sku_name_zh: "测试 SKU",
                attributes: [{ name_zh: "颜色", value_zh: "蓝色" }],
                lifecycle_status: "ACTIVE",
                identity_needs_review: false,
                has_confirmed_snapshot: true,
                version: 0,
                selection_status: "PENDING",
                quantities: {
                  main: 0,
                  scene: 0,
                  benefit: 0,
                  dimension: 0,
                  usage: 0,
                  package: 0,
                  comparison: 0,
                },
                insufficient_reason: null,
                requires_revalidation: false,
                blockers: [],
                dimension_evidence_status: "NOT_REQUIRED",
              },
            ],
          }),
    );
    vi.stubGlobal("fetch", fetcher);

    renderApp(`/o/guangxu-internal/w/ru-ozon/products/${productId}/skus`);

    expect(
      await screen.findByRole(
        "heading",
        { name: "SKU 制作配置" },
        { timeout: 4_000 },
      ),
    ).toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledWith(
      `/api/v1/products/${productId}/skus`,
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("blocks a direct imports URL before the business API when import capability is missing", async () => {
    installMatchMedia();
    const fetcher = vi.fn(async (input: RequestInfo | URL) =>
      String(input) === "/api/v1/auth/me"
        ? Response.json(authenticatedUser([]))
        : Response.json({ items: [], next_cursor: null }),
    );
    vi.stubGlobal("fetch", fetcher);

    renderApp("/o/guangxu-internal/w/ru-ozon/imports");

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("当前账号能力不足")).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "自有商品导入" }),
    ).not.toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledWith(
      "/api/v1/auth/me",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("blocks a direct product SKU URL unless both navigation capabilities are present", async () => {
    const fetcher = vi.fn(async () =>
      Response.json(authenticatedUser(["product:read"])),
    );
    vi.stubGlobal("fetch", fetcher);

    renderApp(
      "/o/guangxu-internal/w/ru-ozon/products/bfd520c0-56cc-46e2-8934-8a4e3f6fd30e/skus",
    );

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("当前账号能力不足")).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "SKU 制作配置" }),
    ).not.toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("renders a planned capability through the protected shell without business requests or fake global actions", async () => {
    installMatchMedia();
    const fetcher = vi.fn(async (input: RequestInfo | URL) =>
      String(input) === "/api/v1/auth/me"
        ? Response.json(authenticatedUser([]))
        : Response.json({ code: "UNEXPECTED_BUSINESS_REQUEST" }, { status: 500 }),
    );
    vi.stubGlobal("fetch", fetcher);

    renderApp(
      "/o/guangxu-internal/w/ru-ozon/capabilities/orders-after-sales-075",
    );

    expect(
      await screen.findByRole("heading", { level: 1 }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "全局搜索（规划中）" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "通知（规划中）" }),
    ).toBeDisabled();
    expect(screen.getByRole("link", { name: "帮助与路线图" })).toHaveAttribute(
      "href",
      "/roadmap",
    );
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledWith(
      "/api/v1/auth/me",
      expect.objectContaining({ credentials: "include" }),
    );
  });
});
