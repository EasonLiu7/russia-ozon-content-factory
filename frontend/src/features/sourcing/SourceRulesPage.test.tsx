import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import * as ruleApi from "./ruleApi";
import { SourceRulesPage } from "./SourceRulesPage";

vi.mock("./ruleApi", async () => {
  const actual = await vi.importActual<typeof import("./ruleApi")>("./ruleApi");
  return { ...actual, listRules: vi.fn(), listRuns: vi.fn() };
});

class ResizeObserverStub implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal("ResizeObserver", ResizeObserverStub);
Object.defineProperty(window, "matchMedia", {
  configurable: true,
  value: vi.fn(() => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  })),
});

beforeEach(() => {
  vi.mocked(ruleApi.listRules).mockResolvedValue([]);
  vi.mocked(ruleApi.listRuns).mockResolvedValue([]);
});

it("智能采集策略归入产品域并保留采集与货源专业分组", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <SourceRulesPage />
    </QueryClientProvider>,
  );

  expect(await screen.findByRole("heading", { name: "智能采集策略" })).toBeVisible();
  expect(screen.getByText("AI工作台 / 自动采集")).toBeVisible();
});
