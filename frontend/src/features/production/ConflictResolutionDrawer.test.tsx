import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  ConflictResolutionDrawer,
  diffProductionConfig,
} from "./ConflictResolutionDrawer";
import type { ProductSku, ProductionDraft } from "./types";

const server: ProductSku = {
  sku_id: "sku-1",
  supplier_sku_id: "supplier-1",
  supplier_sku_name_zh: "红色大号",
  attributes: [],
  lifecycle_status: "ACTIVE",
  identity_needs_review: false,
  has_confirmed_snapshot: true,
  version: 7,
  selection_status: "NOT_SELECTED",
  quantities: { main: 0, scene: 0, benefit: 0, dimension: 0, usage: 0, package: 0, comparison: 0 },
  insufficient_reason: null,
  requires_revalidation: false,
  blockers: [],
  dimension_evidence_status: "NOT_REQUIRED",
};
const draft: ProductionDraft = {
  selectionStatus: "SELECTED",
  quantities: { ...server.quantities, main: 2 },
  insufficientReason: null,
};

beforeEach(() => {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(() => true),
    })),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ConflictResolutionDrawer", () => {
  it("shows field differences and requires an explicit resolution path", () => {
    expect(diffProductionConfig(draft, server).map((entry) => entry.label)).toEqual([
      "制作选择",
      "主图数量",
    ]);
    const useServer = vi.fn();
    const resubmit = vi.fn();

    render(
      <ConflictResolutionDrawer
        conflictHintVersion={6}
        draft={draft}
        onClose={vi.fn()}
        onResubmit={resubmit}
        onUseServer={useServer}
        open
        server={server}
      />,
    );

    expect(screen.getByText("冲突提示版本 6；权威读取版本 7")).toBeInTheDocument();
    expect(screen.getByText("制作选择")).toBeInTheDocument();
    expect(screen.getByText("主图数量")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "使用服务器值" }));
    expect(useServer).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "基于版本 7 重交本地草稿" }));
    expect(resubmit).toHaveBeenCalledTimes(1);
  });
});
