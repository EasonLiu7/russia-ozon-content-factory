import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { logout } from "./api";
import { LoginPage } from "./LoginPage";

function CurrentLocation() {
  const location = useLocation();
  return <output aria-label="当前位置">{`${location.pathname}${location.search}`}</output>;
}

function renderLogin(route = "/login") {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  });

  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[route]}>
        <CurrentLocation />
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/workspace/imports" element={<h1>资料导入</h1>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  return { ...view, queryClient };
}

beforeEach(() => {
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
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("LoginPage", () => {
  it("presents a dedicated identity on the ops channel", () => {
    vi.stubEnv("VITE_APP_CHANNEL", "ops");

    renderLogin();

    expect(
      screen.getByRole("heading", { name: "登录光序 OPS" }),
    ).toBeInTheDocument();
    expect(screen.getByText("仅限光序内部运维人员")).toBeInTheDocument();
  });

  it("clears all in-memory query data after logout succeeds", async () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(["private-imports"], { visible: true });
    const fetcher = vi.fn(async () => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetcher);

    await logout(queryClient);

    expect(queryClient.getQueryData(["private-imports"])).toBeUndefined();
    expect(fetcher).toHaveBeenCalledWith(
      "/api/v1/auth/logout",
      expect.objectContaining({ credentials: "include", method: "POST" }),
    );
  });

  it("keeps an authentication failure on the login page without persisting credentials", async () => {
    const storageWrite = vi.spyOn(Storage.prototype, "setItem");
    const fetcher = vi.fn(async () =>
      Response.json(
        { code: "AUTHENTICATION_FAILED", message: "账号或密码错误" },
        { status: 401 },
      ),
    );
    vi.stubGlobal("fetch", fetcher);
    renderLogin("/login?returnTo=%2Fimports");

    await userEvent.type(screen.getByLabelText("邮箱"), "owner@example.com");
    await userEvent.type(screen.getByLabelText("密码"), "not-the-password");
    await userEvent.click(screen.getByRole("button", { name: "登录" }));

    expect(await screen.findByText("账号或密码错误")).toBeInTheDocument();
    expect(screen.getByLabelText("当前位置")).toHaveTextContent(
      "/login?returnTo=%2Fimports",
    );
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(storageWrite).not.toHaveBeenCalled();
  });

  it("never exposes the submitted password through MutationCache after submit or unmount", async () => {
    const password = "must-not-enter-mutation-cache";
    const fetcher = vi.fn(async () =>
      Response.json(
        { code: "AUTHENTICATION_FAILED", message: "账号或密码错误" },
        { status: 401 },
      ),
    );
    vi.stubGlobal("fetch", fetcher);
    const { queryClient, unmount } = renderLogin();

    await userEvent.type(screen.getByLabelText("邮箱"), "owner@example.com");
    await userEvent.type(screen.getByLabelText("密码"), password);
    await userEvent.click(screen.getByRole("button", { name: "登录" }));

    expect(await screen.findByText("账号或密码错误")).toBeInTheDocument();
    expect(screen.getByLabelText("密码")).toHaveValue("");
    const submittedVariables = queryClient
      .getMutationCache()
      .getAll()
      .map((mutation) => mutation.state.variables);
    expect(JSON.stringify(submittedVariables)).not.toContain(password);

    unmount();
    expect(
      JSON.stringify(
        queryClient
          .getMutationCache()
          .getAll()
          .map((mutation) => mutation.state.variables),
      ),
    ).not.toContain(password);
  });

  it("uses only a safe in-app return address after a successful login", async () => {
    const storageWrite = vi.spyOn(Storage.prototype, "setItem");
    const fetcher = vi.fn(async () => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetcher);
    renderLogin("/login?returnTo=https%3A%2F%2Fattacker.example");

    await userEvent.type(screen.getByLabelText("邮箱"), "owner@example.com");
    await userEvent.type(screen.getByLabelText("密码"), "only-in-memory");
    await userEvent.click(screen.getByRole("button", { name: "登录" }));

    expect(await screen.findByRole("heading", { name: "资料导入" })).toBeInTheDocument();
    expect(screen.getByLabelText("当前位置")).toHaveTextContent(
      "/workspace/imports",
    );
    expect(storageWrite).not.toHaveBeenCalled();
  });
});
