import { describe, expect, it, vi } from "vitest";

import {
  buildBatchSubmissionGroups,
  mergeRetriedBatchResult,
  retryFailedSubmissionItems,
  runBatchSubmission,
} from "./batchSubmission";
import type {
  BatchSubmissionGroup,
  BatchSubmissionResult,
} from "./batchSubmission";
import { batchUpdateSkuProductionConfigs } from "./api";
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
    expect(groups.map((group) => group.groupNumber)).toEqual([1, 2, 3]);
    expect(groups.map((group) => group.idempotencyKey)).toEqual([
      "key-1",
      "key-2",
      "key-3",
    ]);
    expect(groups.flatMap((group) => group.items.map((entry) => entry.skuId))).toEqual(
      values.map((entry) => entry.skuId),
    );
  });

  it("sends each 100-item group through the real HTTP client with independent keys and item versions", async () => {
    const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body)) as {
        items: Array<{ sku_id: string; expected_version: number }>;
      };
      return Response.json({
        items: body.items.map((entry) => ({
          sku_id: entry.sku_id,
          status: "SUCCEEDED",
          result: null,
          error_code: null,
          current_version: null,
        })),
      });
    });
    vi.stubGlobal("fetch", fetcher);
    const controller = new AbortController();
    const groups = buildBatchSubmissionGroups(
      Array.from({ length: 101 }, (_, index) => item(index + 1)),
      vi.fn().mockReturnValueOnce("http-group-a").mockReturnValueOnce("http-group-b"),
    );

    await runBatchSubmission(groups, {
      signal: controller.signal,
      submitGroup: (group, signal) =>
        batchUpdateSkuProductionConfigs({
          idempotencyKey: group.idempotencyKey,
          items: group.items,
          signal,
        }),
    });

    expect(fetcher).toHaveBeenCalledTimes(2);
    const calls = fetcher.mock.calls.map(([, init]) => ({
      body: JSON.parse(String(init?.body)) as {
        items: Array<{ sku_id: string; expected_version: number }>;
      },
      key: new Headers(init?.headers).get("Idempotency-Key"),
      method: init?.method,
      signal: init?.signal,
    }));
    expect(calls.map((call) => call.body.items.length)).toEqual([100, 1]);
    expect(calls.map((call) => call.key)).toEqual(["http-group-a", "http-group-b"]);
    expect(calls.map((call) => call.method)).toEqual(["POST", "POST"]);
    expect(calls.every((call) => call.signal === controller.signal)).toBe(true);
    expect(
      calls.flatMap((call) =>
        call.body.items.map((entry) => [entry.sku_id, entry.expected_version]),
      ),
    ).toEqual(
      Array.from({ length: 101 }, (_, index) => [
        `sku-${String(index + 1).padStart(3, "0")}`,
        index + 1,
      ]),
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
    expect(result.counts).toEqual({
      succeeded: 101,
      failed: 0,
      ambiguous: 0,
      unsubmitted: 0,
    });
  });

  it("keeps repeated unknown results separate from failures and only replays the original group identity", async () => {
    const groups = buildBatchSubmissionGroups(
      Array.from({ length: 101 }, (_, index) => item(index + 1)),
      vi.fn().mockReturnValueOnce("original-group-key").mockReturnValueOnce("never-started-key"),
    );
    const observedKeys: string[] = [];
    const alwaysUnknown = vi.fn(async (group: { idempotencyKey: string }) => {
      observedKeys.push(group.idempotencyKey);
      throw new TypeError("response lost after send");
    });

    const first = await runBatchSubmission(groups, { submitGroup: alwaysUnknown });

    expect(first.counts).toEqual({
      succeeded: 0,
      failed: 0,
      ambiguous: 100,
      unsubmitted: 1,
    });
    expect(first.failedItems).toEqual([]);
    expect(first.ambiguousGroups).toEqual([
      expect.objectContaining({
        resolutionStatus: "AWAITING_EXPLICIT_RESOLUTION",
        group: expect.objectContaining({ idempotencyKey: "original-group-key" }),
      }),
    ]);
    expect(first.unsubmittedGroups).toEqual([
      expect.objectContaining({ idempotencyKey: "never-started-key" }),
    ]);
    expect(observedKeys).toEqual(["original-group-key", "original-group-key"]);

    const replay = await runBatchSubmission(
      first.ambiguousGroups.map((entry) => entry.group),
      { submitGroup: alwaysUnknown },
    );

    expect(replay.counts.ambiguous).toBe(100);
    expect(replay.failedItems).toEqual([]);
    expect(observedKeys).toEqual([
      "original-group-key",
      "original-group-key",
      "original-group-key",
      "original-group-key",
    ]);
  });

  it("preserves the original group number when an ambiguous group is replayed", async () => {
    const groups = buildBatchSubmissionGroups(
      Array.from({ length: 101 }, (_, index) => item(index + 1)),
      vi.fn().mockReturnValueOnce("group-a").mockReturnValueOnce("group-b"),
    );
    const first = await runBatchSubmission(groups, {
      submitGroup: vi.fn(async (group: BatchSubmissionGroup) => {
        if (group.groupNumber === 2) {
          throw new TypeError("response lost after send");
        }
        return {
          items: group.items.map((entry) => ({
            sku_id: entry.skuId,
            status: "SUCCEEDED" as const,
            result: null,
            error_code: null,
            current_version: null,
          })),
        };
      }),
    });

    expect(first.ambiguousGroups[0]?.group.groupNumber).toBe(2);

    const replay = await runBatchSubmission(
      first.ambiguousGroups.map((entry) => entry.group),
      {
        submitGroup: async () => {
          throw new Error("deterministic failure");
        },
      },
    );

    expect(replay.failedGroups).toEqual([
      {
        groupNumber: 2,
        itemCount: 1,
        reason: "REQUEST_REJECTED",
      },
    ]);
  });

  it("records a stable failed-group projection without retaining internal error details", async () => {
    const groups = buildBatchSubmissionGroups(
      [item(1), item(2)],
      () => "group-secret-key",
    );

    const result = await runBatchSubmission(groups, {
      submitGroup: async () => {
        throw new Error("SQL https://private/object-key");
      },
    });

    expect(result.failedGroups).toEqual([
      {
        groupNumber: 1,
        itemCount: 2,
        reason: "REQUEST_REJECTED",
      },
    ]);
    expect(JSON.stringify(result.failedGroups)).not.toMatch(
      /SQL|private|object-key|group-secret-key/u,
    );
  });

  it("merges a retry without dropping conflicts and rebases new group numbers after preserved state", () => {
    const conflictItem = item(2);
    const retriedItem = item(3);
    const previous: BatchSubmissionResult = {
      counts: { succeeded: 1, failed: 2, ambiguous: 1, unsubmitted: 1 },
      maxExecutedGroupNumber: 2,
      ambiguousGroups: [
        {
          group: {
            groupNumber: 2,
            idempotencyKey: "existing-ambiguous",
            items: [item(4)],
          },
          resolutionStatus: "AWAITING_EXPLICIT_RESOLUTION",
        },
      ],
      failedGroups: [
        { groupNumber: 1, itemCount: 1, reason: "REQUEST_REJECTED" },
      ],
      failedItems: [retriedItem, conflictItem],
      failureResults: [
        {
          sku_id: conflictItem.skuId,
          status: "FAILED",
          result: null,
          error_code: "SKU_CONFIG_VERSION_CONFLICT",
          current_version: 9,
        },
      ],
      succeededSkuIds: [item(1).skuId],
      unsubmittedGroups: [
        {
          groupNumber: 3,
          idempotencyKey: "existing-unsubmitted",
          items: [item(5)],
        },
      ],
    };
    const retry: BatchSubmissionResult = {
      counts: { succeeded: 0, failed: 1, ambiguous: 0, unsubmitted: 0 },
      maxExecutedGroupNumber: 1,
      ambiguousGroups: [],
      failedGroups: [
        { groupNumber: 1, itemCount: 1, reason: "REQUEST_REJECTED" },
      ],
      failedItems: [retriedItem],
      failureResults: [],
      succeededSkuIds: [],
      unsubmittedGroups: [],
    };

    const merged = mergeRetriedBatchResult(
      previous,
      retry,
      new Set([retriedItem.skuId]),
    );

    expect(merged.counts).toEqual({
      succeeded: 1,
      failed: 2,
      ambiguous: 1,
      unsubmitted: 1,
    });
    expect(merged.failureResults).toEqual(previous.failureResults);
    expect(merged.failedGroups).toEqual([
      { groupNumber: 4, itemCount: 1, reason: "REQUEST_REJECTED" },
    ]);
    expect(merged.ambiguousGroups).toEqual(previous.ambiguousGroups);
    expect(merged.unsubmittedGroups).toEqual(previous.unsubmittedGroups);
    expect(merged.maxExecutedGroupNumber).toBe(4);
  });

  it("rebases a retry group after the executed maximum even when prior group projections are empty", () => {
    const retriedItem = item(3);
    const previous: BatchSubmissionResult = {
      counts: { succeeded: 2, failed: 1, ambiguous: 0, unsubmitted: 0 },
      maxExecutedGroupNumber: 3,
      ambiguousGroups: [],
      failedGroups: [],
      failedItems: [retriedItem],
      failureResults: [
        {
          sku_id: retriedItem.skuId,
          status: "FAILED",
          result: null,
          error_code: "SKU_CONFIG_QUANTITY_INVALID",
          current_version: null,
        },
      ],
      succeededSkuIds: [item(1).skuId, item(2).skuId],
      unsubmittedGroups: [],
    };
    const retry: BatchSubmissionResult = {
      counts: { succeeded: 0, failed: 0, ambiguous: 1, unsubmitted: 0 },
      maxExecutedGroupNumber: 1,
      ambiguousGroups: [
        {
          group: {
            groupNumber: 1,
            idempotencyKey: "retry-ambiguous",
            items: [retriedItem],
          },
          resolutionStatus: "AWAITING_EXPLICIT_RESOLUTION",
        },
      ],
      failedGroups: [],
      failedItems: [],
      failureResults: [],
      succeededSkuIds: [],
      unsubmittedGroups: [],
    };

    const merged = mergeRetriedBatchResult(
      previous,
      retry,
      new Set([retriedItem.skuId]),
    );

    expect(merged.ambiguousGroups[0].group.groupNumber).toBe(4);
    expect(merged.maxExecutedGroupNumber).toBe(4);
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
      draft: {
        ...item(Number(skuId.slice(-1))).draft,
        quantities: {
          ...item(Number(skuId.slice(-1))).draft.quantities,
          main: skuId === "sku-002" ? 8 : 4,
        },
      },
    }));
    const retrySubmit = vi.fn(async (retryGroups) => ({
      counts: {
        succeeded: retryGroups[0].items.length,
        failed: 0,
        ambiguous: 0,
        unsubmitted: 0,
      },
      maxExecutedGroupNumber: 1,
      ambiguousGroups: [],
      failedGroups: [],
      failedItems: [],
      failureResults: [],
      succeededSkuIds: retryGroups[0].items.map((entry: ProductionSubmissionItem) => entry.skuId),
      unsubmittedGroups: [],
    }));

    const retried = await retryFailedSubmissionItems(first.failedItems, {
      getLatest,
      keyFactory: () => "retry-key",
      run: retrySubmit,
    });

    expect(first.counts).toEqual({
      succeeded: 1,
      failed: 2,
      ambiguous: 0,
      unsubmitted: 0,
    });
    expect(getLatest).toHaveBeenCalledTimes(2);
    expect(retrySubmit.mock.calls[0][0][0].items.map((entry: ProductionSubmissionItem) => [
      entry.skuId,
      entry.expectedVersion,
      entry.draft.quantities.main,
    ])).toEqual([
      ["sku-002", 8, 8],
      ["sku-003", 4, 4],
    ]);
    expect(retried.result.counts.succeeded).toBe(2);
    expect(retried.submittedItems).toEqual(
      retrySubmit.mock.calls[0][0][0].items,
    );
  });
});
