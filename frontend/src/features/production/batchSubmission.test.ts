import { describe, expect, it, vi } from "vitest";

import {
  buildBatchSubmissionGroups,
  retryFailedSubmissionItems,
  runBatchSubmission,
} from "./batchSubmission";
import type { ProductionSubmissionItem } from "./types";

const ZERO = {
  main: 0,
  scene: 0,
  benefit: 0,
  dimension: 0,
  usage: 0,
  package: 0,
  comparison: 0,
};

function item(index: number): ProductionSubmissionItem {
  return {
    skuId: `sku-${String(index).padStart(3, "0")}`,
    expectedVersion: index,
    draft: {
      selectionStatus: "SELECTED",
      quantities: { ...ZERO, main: 1 },
      insufficientReason: null,
    },
  };
}

describe("batch submission", () => {
  it("keeps stable order, splits every 100 items, and gives each group its own key", () => {
    const values = Array.from({ length: 205 }, (_, index) => item(index + 1));
    const keyFactory = vi
      .fn()
      .mockReturnValueOnce("key-1")
      .mockReturnValueOnce("key-2")
      .mockReturnValueOnce("key-3");

    const groups = buildBatchSubmissionGroups(values, keyFactory);

    expect(groups.map((group) => group.items.length)).toEqual([100, 100, 5]);
    expect(groups.map((group) => group.idempotencyKey)).toEqual([
      "key-1",
      "key-2",
      "key-3",
    ]);
    expect(groups.flatMap((group) => group.items.map((entry) => entry.skuId))).toEqual(
      values.map((entry) => entry.skuId),
    );
  });

  it("submits groups strictly in order and reuses the same key for an ambiguous retry", async () => {
    const active: string[] = [];
    const calls: string[] = [];
    const submitGroup = vi.fn(async (group: { idempotencyKey: string; items: readonly ProductionSubmissionItem[] }) => {
      calls.push(group.idempotencyKey);
      active.push(group.idempotencyKey);
      expect(active).toHaveLength(1);
      active.pop();
      if (calls.length === 1) {
        throw new TypeError("network result unknown");
      }
      return {
        items: group.items.map((entry) => ({
          sku_id: entry.skuId,
          status: "SUCCEEDED" as const,
          result: {
            version: entry.expectedVersion + 1,
            selection_status: entry.draft.selectionStatus,
            quantities: entry.draft.quantities,
            insufficient_reason: entry.draft.insufficientReason,
            requires_revalidation: false,
            blockers: [],
            dimension_evidence_status: "NOT_REQUIRED" as const,
            quantities_cleared: false,
          },
          error_code: null,
          current_version: null,
        })),
      };
    });
    const groups = buildBatchSubmissionGroups(
      Array.from({ length: 101 }, (_, index) => item(index + 1)),
      vi.fn().mockReturnValueOnce("group-a").mockReturnValueOnce("group-b"),
    );

    const result = await runBatchSubmission(groups, { submitGroup });

    expect(calls).toEqual(["group-a", "group-a", "group-b"]);
    expect(result.counts).toEqual({ succeeded: 101, failed: 0, unsubmitted: 0 });
  });

  it("counts partial results without rollback and retries only failures after authoritative GET", async () => {
    const values = [item(1), item(2), item(3)];
    const groups = buildBatchSubmissionGroups(values, () => "first-key");
    const submitGroup = vi.fn(async () => ({
      items: [
        {
          sku_id: "sku-001",
          status: "SUCCEEDED" as const,
          result: null,
          error_code: null,
          current_version: null,
        },
        {
          sku_id: "sku-002",
          status: "FAILED" as const,
          result: null,
          error_code: "SKU_CONFIG_VERSION_CONFLICT",
          current_version: 7,
        },
        {
          sku_id: "sku-003",
          status: "FAILED" as const,
          result: null,
          error_code: "SKU_CONFIG_QUANTITY_INVALID",
          current_version: null,
        },
      ],
    }));
    const first = await runBatchSubmission(groups, { submitGroup });
    const getLatest = vi.fn(async (skuId: string) => ({
      ...item(Number(skuId.slice(-1))),
      expectedVersion: skuId === "sku-002" ? 8 : 4,
    }));
    const retrySubmit = vi.fn(async (retryGroups) => ({
      counts: { succeeded: retryGroups[0].items.length, failed: 0, unsubmitted: 0 },
      failedItems: [],
      failureResults: [],
      succeededSkuIds: retryGroups[0].items.map((entry: ProductionSubmissionItem) => entry.skuId),
    }));

    const retried = await retryFailedSubmissionItems(first.failedItems, {
      getLatest,
      keyFactory: () => "retry-key",
      run: retrySubmit,
    });

    expect(first.counts).toEqual({ succeeded: 1, failed: 2, unsubmitted: 0 });
    expect(getLatest).toHaveBeenCalledTimes(2);
    expect(retrySubmit.mock.calls[0][0][0].items.map((entry: ProductionSubmissionItem) => [
      entry.skuId,
      entry.expectedVersion,
    ])).toEqual([
      ["sku-002", 8],
      ["sku-003", 4],
    ]);
    expect(retried.counts.succeeded).toBe(2);
  });
});
