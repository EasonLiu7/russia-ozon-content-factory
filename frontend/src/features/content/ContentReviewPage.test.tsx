import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";

import { listMasterProducts } from "@/features/merchandising/api";
import { ContentReviewPage } from "./ContentReviewPage";

vi.mock("@/features/merchandising/api", () => ({ listMasterProducts: vi.fn() }));
vi.mock("./api", () => ({
  freezeContentDraft: vi.fn(),
  getContentQuality: vi.fn(),
  getExportPreview: vi.fn(),
  listContentDrafts: vi.fn(),
  listContentPackages: vi.fn(),
  reviewContentDraft: vi.fn(),
}));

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
  vi.mocked(listMasterProducts).mockResolvedValue({ items: [], total: 0 });
});

it("内容审核归入 AI 工作台并保留内容审核专业分组", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ContentReviewPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect(await screen.findByRole("heading", { name: "内容审核与冻结" })).toBeVisible();
  expect(screen.getByText("AI工作台 / 内容审核")).toBeVisible();
});
