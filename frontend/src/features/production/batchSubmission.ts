import type {
  BatchProductionItemResponse,
  BatchProductionResponse,
  ProductionSubmissionItem,
} from "./types";

export interface BatchSubmissionGroup {
  groupNumber: number;
  idempotencyKey: string;
  items: readonly ProductionSubmissionItem[];
}

export interface BatchSubmissionCounts {
  succeeded: number;
  failed: number;
  ambiguous: number;
  unsubmitted: number;
}

export interface AmbiguousSubmissionGroup {
  group: BatchSubmissionGroup;
  resolutionStatus: "AWAITING_EXPLICIT_RESOLUTION";
}

export interface FailedSubmissionGroup {
  groupNumber: number;
  itemCount: number;
  reason: "REQUEST_REJECTED";
}

export interface BatchSubmissionResult {
  counts: BatchSubmissionCounts;
  ambiguousGroups: readonly AmbiguousSubmissionGroup[];
  failedGroups: readonly FailedSubmissionGroup[];
  failedItems: readonly ProductionSubmissionItem[];
  failureResults: readonly BatchProductionItemResponse[];
  succeededSkuIds: readonly string[];
  unsubmittedGroups: readonly BatchSubmissionGroup[];
}

type SubmitGroup = (
  group: BatchSubmissionGroup,
  signal?: AbortSignal,
) => Promise<BatchProductionResponse>;

function defaultKeyFactory() {
  return crypto.randomUUID();
}

export function buildBatchSubmissionGroups(
  items: readonly ProductionSubmissionItem[],
  keyFactory: () => string = defaultKeyFactory,
): readonly BatchSubmissionGroup[] {
  const groups: BatchSubmissionGroup[] = [];
  for (let offset = 0; offset < items.length; offset += 100) {
    groups.push({
      groupNumber: groups.length + 1,
      idempotencyKey: keyFactory(),
      items: items.slice(offset, offset + 100),
    });
  }
  return groups;
}

function isAmbiguousNetworkFailure(error: unknown) {
  return error instanceof TypeError;
}

function indexItems(items: readonly ProductionSubmissionItem[]) {
  return new Map(items.map((item) => [item.skuId, item]));
}

export async function runBatchSubmission(
  groups: readonly BatchSubmissionGroup[],
  {
    signal,
    submitGroup,
  }: {
    signal?: AbortSignal;
    submitGroup: SubmitGroup;
  },
): Promise<BatchSubmissionResult> {
  const counts: BatchSubmissionCounts = {
    succeeded: 0,
    failed: 0,
    ambiguous: 0,
    unsubmitted: 0,
  };
  const ambiguousGroups: AmbiguousSubmissionGroup[] = [];
  const failedGroups: FailedSubmissionGroup[] = [];
  const failedItems: ProductionSubmissionItem[] = [];
  const failureResults: BatchProductionItemResponse[] = [];
  const succeededSkuIds: string[] = [];
  let unsubmittedGroups: readonly BatchSubmissionGroup[] = [];

  for (let groupIndex = 0; groupIndex < groups.length; groupIndex += 1) {
    const group = groups[groupIndex];
    let response: BatchProductionResponse;
    try {
      response = await submitGroup(group, signal);
    } catch (firstError) {
      if (!isAmbiguousNetworkFailure(firstError) || signal?.aborted) {
        counts.failed += group.items.length;
        failedItems.push(...group.items);
        failedGroups.push({
          groupNumber: group.groupNumber,
          itemCount: group.items.length,
          reason: "REQUEST_REJECTED",
        });
        unsubmittedGroups = groups.slice(groupIndex + 1);
        counts.unsubmitted += unsubmittedGroups
          .reduce((total, pending) => total + pending.items.length, 0);
        break;
      }
      try {
        // The payload and key are intentionally identical because the first result is unknown.
        response = await submitGroup(group, signal);
      } catch (secondError) {
        if (isAmbiguousNetworkFailure(secondError) && !signal?.aborted) {
          counts.ambiguous += group.items.length;
          ambiguousGroups.push({
            group,
            resolutionStatus: "AWAITING_EXPLICIT_RESOLUTION",
          });
        } else {
          counts.failed += group.items.length;
          failedItems.push(...group.items);
          failedGroups.push({
            groupNumber: group.groupNumber,
            itemCount: group.items.length,
            reason: "REQUEST_REJECTED",
          });
        }
        unsubmittedGroups = groups.slice(groupIndex + 1);
        counts.unsubmitted += unsubmittedGroups
          .reduce((total, pending) => total + pending.items.length, 0);
        break;
      }
    }

    const bySkuId = indexItems(group.items);
    for (const itemResult of response.items) {
      const original = bySkuId.get(itemResult.sku_id);
      if (!original) {
        continue;
      }
      if (itemResult.status === "SUCCEEDED") {
        counts.succeeded += 1;
        succeededSkuIds.push(itemResult.sku_id);
      } else {
        counts.failed += 1;
        failedItems.push(original);
        failureResults.push(itemResult);
      }
    }
  }

  return {
    counts,
    ambiguousGroups,
    failedGroups,
    failedItems,
    failureResults,
    succeededSkuIds,
    unsubmittedGroups,
  };
}

export async function retryFailedSubmissionItems(
  failedItems: readonly ProductionSubmissionItem[],
  {
    getLatest,
    keyFactory = defaultKeyFactory,
    run,
  }: {
    getLatest: (skuId: string) => Promise<ProductionSubmissionItem>;
    keyFactory?: () => string;
    run: (
      groups: readonly BatchSubmissionGroup[],
    ) => Promise<BatchSubmissionResult>;
  },
) {
  const refreshed: ProductionSubmissionItem[] = [];
  for (const item of failedItems) {
    const latest = await getLatest(item.skuId);
    refreshed.push({
      ...item,
      expectedVersion: latest.expectedVersion,
    });
  }
  return run(buildBatchSubmissionGroups(refreshed, keyFactory));
}
