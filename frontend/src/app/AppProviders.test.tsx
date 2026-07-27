import { QueryClient } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "@/shared/api/client";
import { ApiError } from "@/shared/api/errors";

import { AppProviders } from "./AppProviders";

function CurrentLocation() {
  const location = useLocation();
  return (
    <output aria-label="当前位置">
      {`${location.pathname}${location.search}${location.hash}`}
    </output>
  );
}

function createTestQueryClient() {
  return new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  });
}

function renderProviders(route: string, queryClient: QueryClient) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AppProviders queryClient={queryClient}>
        <CurrentLocation />
        <Routes>
          <Route path="/login" element={<h1>登录光序 ERP</h1>} />
          <Route path="*" element={<h1>已渲染的受保护业务页</h1>} />
        </Routes>
      </AppProviders>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AppProviders session-invalid handling", () => {
  it("clears private queries and replaces the route with a safe returnTo only once for concurrent business failures", async () => {
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(["private-imports"], { object_key: "must-disappear" });
    const clear = vi.spyOn(queryClient, "clear");
    const fetcher = vi.fn(async () =>
      Response.json(
        { code: "SESSION_INVALID", message: "会话无效或已过期" },
        { status: 401 },
      ),
    );
    vi.stubGlobal("fetch", fetcher);
    renderProviders("/products/sku-1/skus?status=DRAFT#evidence", queryClient);

    expect(
      screen.getByRole("heading", { name: "已渲染的受保护业务页" }),
    ).toBeInTheDocument();

    let results: PromiseSettledResult<unknown>[] = [];
    await act(async () => {
      results = await Promise.allSettled([
        apiClient.request("/api/v1/products/sku-1"),
        apiClient.request("/api/v1/imports"),
      ]);
    });

    expect(results).toHaveLength(2);
    expect(
      results.every(
        (result) =>
          result.status === "rejected" &&
          result.reason instanceof ApiError &&
          result.reason.code === "SESSION_INVALID",
      ),
    ).toBe(true);
    expect(clear).toHaveBeenCalledTimes(1);
    expect(queryClient.getQueryData(["private-imports"])).toBeUndefined();
    expect(await screen.findByRole("heading", { name: "登录光序 ERP" })).toBeInTheDocument();
    expect(screen.getByLabelText("当前位置")).toHaveTextContent(
      "/login?returnTo=%2Fproducts%2Fsku-1%2Fskus%3Fstatus%3DDRAFT%23evidence",
    );
  });

  it.each([
    [401, "AUTHENTICATION_FAILED"],
    [403, "CAPABILITY_REQUIRED"],
  ])("does not clear or navigate for status %s with code %s", async (status, code) => {
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(["private-imports"], { visible: true });
    const clear = vi.spyOn(queryClient, "clear");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ code, message: "request rejected" }, { status })),
    );
    renderProviders("/imports?status=QUEUED", queryClient);

    await act(async () => {
      await expect(apiClient.request("/api/v1/imports")).rejects.toBeInstanceOf(ApiError);
    });

    expect(clear).not.toHaveBeenCalled();
    expect(queryClient.getQueryData(["private-imports"])).toEqual({ visible: true });
    expect(screen.getByLabelText("当前位置")).toHaveTextContent(
      "/imports?status=QUEUED",
    );
  });

  it("unbinds the global handler when AppProviders unmounts", async () => {
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(["private-imports"], { visible: true });
    const clear = vi.spyOn(queryClient, "clear");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json(
          { code: "SESSION_INVALID", message: "会话无效或已过期" },
          { status: 401 },
        ),
      ),
    );
    const { unmount } = renderProviders("/imports", queryClient);

    unmount();
    await expect(apiClient.request("/api/v1/imports")).rejects.toBeInstanceOf(ApiError);

    expect(clear).not.toHaveBeenCalled();
    expect(queryClient.getQueryData(["private-imports"])).toEqual({ visible: true });
  });
});
