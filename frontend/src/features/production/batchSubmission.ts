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
  maxExecutedGroupNumber: number;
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
  let maxExecutedGroupNumber = 0;

  for (let groupIndex = 0; groupIndex < groups.length; groupIndex += 1) {
    const group = groups[groupIndex];
    maxExecutedGroupNumber = Math.max(
      maxExecutedGroupNumber,
      group.groupNumber,
    );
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
    maxExecutedGroupNumber,
    ambiguousGroups,
    failedGroups,
    failedItems,
    failureResults,
    succeededSkuIds,
    unsubmittedGroups,
  };
}

function uniqueItemsBySkuId(
  items: readonly ProductionSubmissionItem[],
): ProductionSubmissionItem[] {
  return [...new Map(items.map((item) => [item.skuId, item])).values()];
}

function uniqueGroupsByKey(
  groups: readonly BatchSubmissionGroup[],
): BatchSubmissionGroup[] {
  return [
    ...new Map(groups.map((group) => [group.idempotencyKey, group])).values(),
  ];
}

export function mergeRetriedBatchResult(
  previous: BatchSubmissionResult,
  retry: BatchSubmissionResult,
  retriedSkuIds: ReadonlySet<string>,
): BatchSubmissionResult {
  const previousFailureResultIds = new Set(
    previous.failureResults.map((failure) => failure.sku_id),
  );
  const previousGroupFailureIds = previous.failedItems
    .filter((item) => !previousFailureResultIds.has(item.skuId))
    .map((item) => item.skuId);
  const retriedEveryPreviousGroupFailure = previousGroupFailureIds.every(
    (skuId) => retriedSkuIds.has(skuId),
  );
  const maxPreviousGroupNumber = Math.max(
    0,
    previous.maxExecutedGroupNumber,
    ...previous.failedGroups.map((group) => group.groupNumber),
    ...previous.ambiguousGroups.map((entry) => entry.group.groupNumber),
    ...previous.unsubmittedGroups.map((group) => group.groupNumber),
  );
  const rebaseGroup = (group: BatchSubmissionGroup): BatchSubmissionGroup => ({
    ...group,
    groupNumber: maxPreviousGroupNumber + group.groupNumber,
  });
  const rebasedRetryAmbiguousGroups = retry.ambiguousGroups.map((entry) => ({
    ...entry,
    group: rebaseGroup(entry.group),
  }));
  const rebasedRetryUnsubmittedGroups = retry.unsubmittedGroups.map(rebaseGroup);
  const mergedFailedItems = uniqueItemsBySkuId([
    ...previous.failedItems.filter((item) => !retriedSkuIds.has(item.skuId)),
    ...retry.failedItems,
  ]);
  const mergedFailureResults = [
    ...previous.failureResults.filter(
      (failure) => !retriedSkuIds.has(failure.sku_id),
    ),
    ...retry.failureResults,
  ];
  const mergedSucceededSkuIds = [
    ...new Set([...previous.succeededSkuIds, ...retry.succeededSkuIds]),
  ];
  const mergedAmbiguousGroups = [
    ...new Map(
      [...previous.ambiguousGroups, ...rebasedRetryAmbiguousGroups].map(
        (entry) => [entry.group.idempotencyKey, entry],
      ),
    ).values(),
  ];
  const mergedUnsubmittedGroups = uniqueGroupsByKey([
    ...previous.unsubmittedGroups,
    ...rebasedRetryUnsubmittedGroups,
  ]);

  return {
    counts: {
      succeeded: mergedSucceededSkuIds.length,
      failed: mergedFailedItems.length,
      ambiguous: mergedAmbiguousGroups.reduce(
        (total, entry) => total + entry.group.items.length,
        0,
      ),
      unsubmitted: mergedUnsubmittedGroups.reduce(
        (total, group) => total + group.items.length,
        0,
      ),
    },
    maxExecutedGroupNumber:
      maxPreviousGroupNumber + retry.maxExecutedGroupNumber,
    ambiguousGroups: mergedAmbiguousGroups,
    failedGroups: [
      ...(retriedEveryPreviousGroupFailure ? [] : previous.failedGroups),
      ...retry.failedGroups.map((group) => ({
        ...group,
        groupNumber: maxPreviousGroupNumber + group.groupNumber,
      })),
    ],
    failedItems: mergedFailedItems,
    failureResults: mergedFailureResults,
    succeededSkuIds: mergedSucceededSkuIds,
    unsubmittedGroups: mergedUnsubmittedGroups,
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
    refreshed.push(latest);
  }
  const result = await run(buildBatchSubmissionGroups(refreshed, keyFactory));
  return {
    result,
    submittedItems: refreshed,
  };
}
