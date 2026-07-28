import { QueryClient } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RequireSession, safeReturnTo } from "./RequireSession";
import { AppProviders } from "./AppProviders";

function CurrentLocation() {
  const location = useLocation();
  return <output aria-label="当前位置">{`${location.pathname}${location.search}`}</output>;
}

function renderProtected(route: string, queryClient: QueryClient) {
  render(
    <MemoryRouter initialEntries={[route]}>
      <AppProviders queryClient={queryClient}>
        <CurrentLocation />
        <Routes>
          <Route path="/login" element={<h1>登录光序 ERP</h1>} />
          <Route element={<RequireSession />}>
            <Route path="/imports" element={<h1>受保护的资料导入</h1>} />
          </Route>
        </Routes>
      </AppProviders>
    </MemoryRouter>,
  );
}

function createTestQueryClient() {
  return new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("safeReturnTo", () => {
  it.each([
    ["/imports?status=QUEUED", "/imports?status=QUEUED"],
    ["/products/4a0f/skus#selected", "/products/4a0f/skus#selected"],
    ["//attacker.example", "/workspace/imports"],
    ["/\\attacker.example", "/workspace/imports"],
    ["/\n/attacker.example", "/workspace/imports"],
    ["https://attacker.example", "/workspace/imports"],
    ["imports", "/workspace/imports"],
    [null, "/workspace/imports"],
  ])("normalizes %s to %s", (candidate, expected) => {
    expect(safeReturnTo(candidate)).toBe(expected);
  });
});

describe("RequireSession", () => {
  it("clears in-memory query data and safely returns to login only for SESSION_INVALID", async () => {
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(["private-imports"], { object_key: "must-disappear" });
    const storageWrite = vi.spyOn(Storage.prototype, "setItem");
    const fetcher = vi.fn(async () =>
      Response.json(
        { code: "SESSION_INVALID", message: "会话无效或已过期" },
        { status: 401 },
      ),
    );
    vi.stubGlobal("fetch", fetcher);

    renderProtected("/imports?status=QUEUED", queryClient);

    expect(await screen.findByRole("heading", { name: "登录光序 ERP" })).toBeInTheDocument();
    expect(screen.getByLabelText("当前位置")).toHaveTextContent(
      "/login?returnTo=%2Fimports%3Fstatus%3DQUEUED",
    );
    expect(queryClient.getQueryData(["private-imports"])).toBeUndefined();
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(storageWrite).not.toHaveBeenCalled();
  });

  it("shows a capability error without clearing data or entering a redirect loop", async () => {
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(["private-imports"], { visible: true });
    const fetcher = vi.fn(async () =>
      Response.json(
        { code: "CAPABILITY_REQUIRED", message: "当前账号缺少所需能力" },
        { status: 403 },
      ),
    );
    vi.stubGlobal("fetch", fetcher);

    renderProtected("/imports", queryClient);

    expect(await screen.findByText("当前账号能力不足")).toBeInTheDocument();
    expect(screen.getByLabelText("当前位置")).toHaveTextContent("/imports");
    expect(queryClient.getQueryData(["private-imports"])).toEqual({ visible: true });
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("renders the protected route after the real session response is accepted in memory", async () => {
    const queryClient = createTestQueryClient();
    const storageWrite = vi.spyOn(Storage.prototype, "setItem");
    const fetcher = vi.fn(async () =>
      Response.json({
        account_id: "8f776865-fffb-466e-97b6-b710781e66c1",
        email: "owner@example.com",
        roles: ["operator"],
        capabilities: ["import:create"],
      }),
    );
    vi.stubGlobal("fetch", fetcher);

    renderProtected("/imports", queryClient);

    expect(
      await screen.findByRole("heading", { name: "受保护的资料导入" }),
    ).toBeInTheDocument();
    expect(storageWrite).not.toHaveBeenCalled();
  });
});
