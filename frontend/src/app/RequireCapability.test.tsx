import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuthenticatedUser } from "@/features/auth/types";

import { sessionQueryKey } from "./queryClient";
import { RequireCapability } from "./RequireCapability";

const USER: AuthenticatedUser = {
  account_id: "8f776865-fffb-466e-97b6-b710781e66c1",
  email: "owner@example.com",
  roles: ["operator"],
  capabilities: [],
};

function renderGuard(
  navigationItemId: string,
  capabilities: readonly string[],
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  queryClient.setQueryData(sessionQueryKey, {
    ...USER,
    capabilities: [...capabilities],
  });
  const fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);

  render(
    <QueryClientProvider client={queryClient}>
      <RequireCapability navigationItemId={navigationItemId}>
        <h1>受保护业务页面</h1>
      </RequireCapability>
    </QueryClientProvider>,
  );

  return fetcher;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("RequireCapability", () => {
  it.each([
    ["owned-product-import", []],
    ["product-hub-034", ["product:read"]],
    ["product-hub-034", ["sku:configure"]],
    ["system-ecosystem-142", []],
    ["workbench-001", []],
    ["unknown-route-contract", []],
  ])(
    "blocks %s from the cached session when required capabilities are incomplete",
    (navigationItemId, capabilities) => {
      const fetcher = renderGuard(navigationItemId, capabilities);

      expect(screen.getByText("当前账号能力不足")).toBeInTheDocument();
      expect(
        screen.queryByRole("heading", { name: "受保护业务页面" }),
      ).not.toBeInTheDocument();
      expect(fetcher).not.toHaveBeenCalled();
    },
  );

  it.each([
    ["owned-product-import", ["import:create"]],
    ["product-hub-034", ["product:read", "sku:configure"]],
    ["system-ecosystem-142", ["member:manage"]],
    ["system-ecosystem-147", []],
  ])(
    "renders %s from the same cached navigation capability contract",
    (navigationItemId, capabilities) => {
      const fetcher = renderGuard(navigationItemId, capabilities);

      expect(
        screen.getByRole("heading", { name: "受保护业务页面" }),
      ).toBeInTheDocument();
      expect(
        screen.queryByText("当前账号能力不足"),
      ).not.toBeInTheDocument();
      expect(fetcher).not.toHaveBeenCalled();
    },
  );
});
