import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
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

  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[route]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("maps the public login route without probing the session", () => {
    installMatchMedia();
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);

    renderApp("/login");

    expect(screen.getByRole("heading", { name: "登录光序 ERP" })).toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("renders a Chinese 404 for an unknown route without probing the session", () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);

    renderApp("/future-erp-page");

    expect(screen.getByRole("heading", { name: "页面未找到" })).toBeInTheDocument();
    expect(screen.getByText("请检查地址，或返回资料导入页面。")).toBeInTheDocument();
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
    const fetcher = vi.fn(async () =>
      Response.json({
        account_id: "8f776865-fffb-466e-97b6-b710781e66c1",
        email: "owner@example.com",
        roles: ["operator"],
        capabilities: ["import:create"],
      }),
    );
    vi.stubGlobal("fetch", fetcher);

    renderApp("/imports");

    expect(await screen.findByRole("heading", { name: "资料导入" })).toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledWith(
      "/api/v1/auth/me",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("maps the protected product SKU route with its entity identifier", async () => {
    const fetcher = vi.fn(async () =>
      Response.json({
        account_id: "8f776865-fffb-466e-97b6-b710781e66c1",
        email: "owner@example.com",
        roles: ["operator"],
        capabilities: ["product:read"],
      }),
    );
    vi.stubGlobal("fetch", fetcher);

    renderApp("/products/bfd520c0-56cc-46e2-8934-8a4e3f6fd30e/skus");

    expect(
      await screen.findByRole("heading", { name: "SKU 制作配置" }),
    ).toBeInTheDocument();
  });
});
