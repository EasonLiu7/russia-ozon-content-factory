import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { OpsSecurityPage } from "./OpsSecurityPage";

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
});

describe("OpsSecurityPage", () => {
  it("changes the password without retaining either password and returns to login", async () => {
    const fetcher = vi.fn(async () => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetcher);
    const queryClient = new QueryClient({
      defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <OpsSecurityPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    fireEvent.change(screen.getByLabelText("当前密码"), {
      target: { value: "TestOpsPassword12" },
    });
    fireEvent.change(screen.getByLabelText("新密码"), {
      target: { value: "RotatedOpsPass12" },
    });
    fireEvent.change(screen.getByLabelText("确认新密码"), {
      target: { value: "RotatedOpsPass12" },
    });
    fireEvent.click(screen.getByRole("button", { name: "修改密码" }));

    await waitFor(() => {
      expect(fetcher).toHaveBeenCalledWith(
        "/api/v1/auth/change-password",
        expect.objectContaining({
          body: JSON.stringify({
            current_password: "TestOpsPassword12",
            new_password: "RotatedOpsPass12",
          }),
          credentials: "include",
          method: "POST",
        }),
      );
    });
    expect(
      await screen.findByText("密码已修改，请使用新密码重新登录"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("当前密码")).toHaveValue("");
    expect(screen.getByLabelText("新密码")).toHaveValue("");
  });

  it("blocks mismatched confirmation before any request", async () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    const queryClient = new QueryClient();

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <OpsSecurityPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    fireEvent.change(screen.getByLabelText("当前密码"), {
      target: { value: "TestOpsPassword12" },
    });
    fireEvent.change(screen.getByLabelText("新密码"), {
      target: { value: "RotatedOpsPass12" },
    });
    fireEvent.change(screen.getByLabelText("确认新密码"), {
      target: { value: "DifferentPass" },
    });
    fireEvent.click(screen.getByRole("button", { name: "修改密码" }));

    expect(
      await screen.findByText("两次输入的新密码不一致"),
    ).toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });
});
