import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Empty,
  Input,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useEffect, useMemo, useRef, useState } from "react";
import { useBlocker, useParams } from "react-router-dom";

import { AuditDrawer } from "@/features/audit/AuditDrawer";
import { ApiError } from "@/shared/api/errors";

import {
  batchUpdateSkuProductionConfigs,
  getProductSkus,
  updateSkuProductionConfig,
} from "./api";
import {
  buildBatchSubmissionGroups,
  mergeRetriedBatchResult,
  retryFailedSubmissionItems,
  runBatchSubmission,
} from "./batchSubmission";
import type { BatchSubmissionResult } from "./batchSubmission";
import { ConflictResolutionDrawer } from "./ConflictResolutionDrawer";
import { ProductionConfigDrawer } from "./ProductionConfigDrawer";
import { createProductionDraft } from "./productionRules";
import {
  blockerLabel,
  lifecycleLabel,
  selectionLabel,
} from "./productionLabels";
import { productionQueryKeys } from "./queryKeys";
import type {
  BatchProductionItemResponse,
  ProductSku,
  ProductionDraft,
  ProductionSubmissionItem,
} from "./types";

const MAX_CLIENT_SKUS = 500;
const PAGE_SIZE = 20;

function draftFromSku(sku: ProductSku): ProductionDraft {
  return createProductionDraft({
    selectionStatus: sku.selection_status,
    quantities: sku.quantities,
    insufficientReason: sku.insufficient_reason,
  });
}

function includesFilter(sku: ProductSku, normalizedFilter: string) {
  if (!normalizedFilter) {
    return true;
  }
  return sku.attributes.some(
    (attribute) =>
      attribute.name_zh.toLocaleLowerCase().includes(normalizedFilter) ||
      attribute.value_zh.toLocaleLowerCase().includes(normalizedFilter),
  );
}

function safeLoadMessage(error: unknown) {
  if (error instanceof ApiError && error.status === 403) {
    return "当前账号能力不足";
  }
  if (error instanceof ApiError && error.status === 404) {
    return "未找到该商品或商品暂无 SKU";
  }
  return "SKU 数据暂时无法加载，请稍后重试";
}

function skuDisplayName(sku: ProductSku | undefined, skuId: string) {
  return sku?.supplier_sku_name_zh ?? sku?.supplier_sku_id ?? skuId;
}

function batchFailureReason(errorCode: string | null) {
  const labels: Record<string, string> = {
    SKU_CONFIG_VERSION_CONFLICT: "配置版本已变化，请逐项处理",
    SKU_CONFIG_NOT_FOUND: "SKU 不存在或当前账号不可访问",
    SKU_CONFIG_SELECTION_INVALID: "制作选择不符合规则",
    SKU_CONFIG_QUANTITY_INVALID: "图片数量不符合规则",
    SKU_CONFIG_TOTAL_LIMIT_EXCEEDED: "图片总数超过限制",
    SKU_CONFIG_INSUFFICIENT_REASON_REQUIRED: "请填写资料不足原因",
    SKU_CONFIG_NOT_ELIGIBLE: "当前 SKU 不允许配置制作任务",
    SKU_CONFIG_DIMENSION_EVIDENCE_REQUIRED: "尺寸图缺少权威证据",
    SKU_CONFIG_DIMENSION_EVIDENCE_STALE: "尺寸证据需要重新确认",
  };
  return labels[errorCode ?? ""] ?? "保存未完成，请读取最新状态后再处理";
}

type ProductSkusPageProps = {
  productId?: string;
};

export function ProductSkusPage({ productId: providedProductId }: ProductSkusPageProps) {
  const params = useParams<{ productId: string }>();
  const productId = providedProductId ?? params.productId ?? "";
  const [attributeFilter, setAttributeFilter] = useState("");
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [draftsBySkuId, setDraftsBySkuId] = useState<
    Readonly<Record<string, ProductionDraft>>
  >({});
  const [editingSkuId, setEditingSkuId] = useState<string | null>(null);
  const [savingSkuId, setSavingSkuId] = useState<string | null>(null);
  const [auditedSkuId, setAuditedSkuId] = useState<string | null>(null);
  const [batchSaving, setBatchSaving] = useState(false);
  const [batchResult, setBatchResult] = useState<BatchSubmissionResult | null>(null);
  const [writeMessage, setWriteMessage] = useState<string | null>(null);
  const [ambiguousSingle, setAmbiguousSingle] = useState<{
    expectedVersion: number;
    idempotencyKey: string;
    item: ProductionSubmissionItem;
    resolutionStatus: "AWAITING_EXPLICIT_RESOLUTION";
  } | null>(null);
  const [conflict, setConflict] = useState<{
    draft: ProductionDraft;
    hintVersion: number | null;
    server: ProductSku;
  } | null>(null);
  const pendingWriteSkuIds = useMemo(() => {
    const pending = new Set<string>();
    if (ambiguousSingle) {
      pending.add(ambiguousSingle.item.skuId);
    }
    if (batchResult && batchResult.ambiguousGroups.length > 0) {
      for (const entry of batchResult.ambiguousGroups) {
        for (const item of entry.group.items) {
          pending.add(item.skuId);
        }
      }
      for (const group of batchResult.unsubmittedGroups) {
        for (const item of group.items) {
          pending.add(item.skuId);
        }
      }
    }
    return pending;
  }, [ambiguousSingle, batchResult]);
  const hasPendingBatchWrite =
    (batchResult?.ambiguousGroups.length ?? 0) > 0;
  const queryClient = useQueryClient();
  const draftsRef = useRef(draftsBySkuId);
  const conflictSequence = useRef(0);
  const activeWriteControllers = useRef(new Set<AbortController>());

  useEffect(() => {
    draftsRef.current = draftsBySkuId;
  }, [draftsBySkuId]);

  useEffect(
    () => () => {
      for (const controller of activeWriteControllers.current) {
        controller.abort();
      }
      activeWriteControllers.current.clear();
    },
    [],
  );

  const query = useQuery({
    enabled: Boolean(productId),
    queryFn: ({ signal }) => getProductSkus({ productId, signal }),
    queryKey: productionQueryKeys.productSkus(productId),
  });

  const allSkus = useMemo(
    () => (query.data?.skus ?? []).slice(0, MAX_CLIENT_SKUS),
    [query.data?.skus],
  );
  const auditedSku =
    allSkus.find((sku) => sku.sku_id === auditedSkuId) ?? null;
  const normalizedFilter = attributeFilter.trim().toLocaleLowerCase();
  const filteredSkus = useMemo(
    () => allSkus.filter((sku) => includesFilter(sku, normalizedFilter)),
    [allSkus, normalizedFilter],
  );
  const selectedIds = useMemo(
    () => new Set(selectedRowKeys.map(String)),
    [selectedRowKeys],
  );
  const hasSelectedPendingDraft = allSkus.some(
    (sku) =>
      selectedIds.has(sku.sku_id) &&
      Boolean(draftsBySkuId[sku.sku_id]) &&
      pendingWriteSkuIds.has(sku.sku_id),
  );
  const editingSku =
    allSkus.find((sku) => sku.sku_id === editingSkuId) ?? null;
  const editingDraft = editingSku
    ? (draftsBySkuId[editingSku.sku_id] ?? draftFromSku(editingSku))
    : null;
  const hasUnsavedDrafts = Object.keys(draftsBySkuId).length > 0;
  const navigationBlocker = useBlocker(hasUnsavedDrafts);

  function clearDrafts(skuIds: readonly string[]) {
    if (skuIds.length === 0) {
      return;
    }
    setDraftsBySkuId((current) => {
      const next = { ...current };
      for (const skuId of skuIds) {
        delete next[skuId];
      }
      return next;
    });
  }

  function clearSubmittedDrafts(
    submittedItems: readonly ProductionSubmissionItem[],
  ) {
    if (submittedItems.length === 0) {
      return;
    }
    const submittedBySkuId = new Map(
      submittedItems.map((item) => [item.skuId, item.draft]),
    );
    setDraftsBySkuId((current) => {
      const next = { ...current };
      for (const [skuId, submittedDraft] of submittedBySkuId) {
        const currentDraft = current[skuId];
        if (
          currentDraft &&
          JSON.stringify(currentDraft) === JSON.stringify(submittedDraft)
        ) {
          delete next[skuId];
        }
      }
      return next;
    });
  }

  async function loadAuthoritativeConflict(
    skuId: string,
    fallbackDraft: ProductionDraft,
    hintVersion: number | null,
    signal: AbortSignal,
  ) {
    const sequence = ++conflictSequence.current;
    const latest = await getProductSkus({ productId, signal });
    if (sequence !== conflictSequence.current) {
      return;
    }
    const server = latest.skus.find((sku) => sku.sku_id === skuId);
    if (!server) {
      setWriteMessage("SKU 已不可访问，请重新加载页面");
      return;
    }
    queryClient.setQueryData(productionQueryKeys.productSkus(productId), latest);
    setEditingSkuId(null);
    setConflict({
      draft: draftsRef.current[skuId] ?? fallbackDraft,
      hintVersion,
      server,
    });
  }

  async function submitSingleWithIdentity(
    item: ProductionSubmissionItem,
    expectedVersion: number,
    idempotencyKey: string,
  ) {
    const controller = new AbortController();
    activeWriteControllers.current.add(controller);
    setSavingSkuId(item.skuId);
    setWriteMessage(null);
    try {
      const request = () =>
        updateSkuProductionConfig({
          idempotencyKey,
          item: { ...item, expectedVersion },
          signal: controller.signal,
        });
      try {
        await request();
      } catch (error) {
        if (error instanceof TypeError) {
          try {
            await request();
          } catch (replayError) {
            if (replayError instanceof TypeError) {
              setAmbiguousSingle({
                expectedVersion,
                idempotencyKey,
                item,
                resolutionStatus: "AWAITING_EXPLICIT_RESOLUTION",
              });
              setEditingSkuId(null);
              return;
            }
            throw replayError;
          }
        } else {
          throw error;
        }
      }
      clearSubmittedDrafts([item]);
      setAmbiguousSingle(null);
      setConflict(null);
      setEditingSkuId(null);
      await queryClient.invalidateQueries({
        queryKey: productionQueryKeys.productSkus(productId),
      });
    } catch (error) {
      if (
        error instanceof ApiError &&
        error.status === 409 &&
        error.code === "SKU_CONFIG_VERSION_CONFLICT"
      ) {
        try {
          await loadAuthoritativeConflict(
            item.skuId,
            item.draft,
            error.currentVersion,
            controller.signal,
          );
        } catch {
          setWriteMessage("冲突后的权威配置暂时无法读取，请稍后重试");
        }
      } else {
        const requestId =
          error instanceof ApiError && error.requestId
            ? `（请求 ID：${error.requestId}）`
            : "";
        setWriteMessage(`保存失败，请稍后重试${requestId}`);
      }
    } finally {
      activeWriteControllers.current.delete(controller);
      setSavingSkuId(null);
    }
  }

  async function saveSingle(
    item: ProductionSubmissionItem,
    expectedVersion = item.expectedVersion,
  ) {
    if (pendingWriteSkuIds.has(item.skuId)) {
      return;
    }
    await submitSingleWithIdentity(
      item,
      expectedVersion,
      crypto.randomUUID(),
    );
  }

  async function resolveSingleAmbiguityByRead() {
    if (!ambiguousSingle) {
      return;
    }
    const controller = new AbortController();
    activeWriteControllers.current.add(controller);
    try {
      const latest = await getProductSkus({
        productId,
        signal: controller.signal,
      });
      queryClient.setQueryData(productionQueryKeys.productSkus(productId), latest);
      const server = latest.skus.find(
        (sku) => sku.sku_id === ambiguousSingle.item.skuId,
      );
      if (
        server &&
        JSON.stringify(draftFromSku(server)) ===
          JSON.stringify(ambiguousSingle.item.draft)
      ) {
        clearSubmittedDrafts([ambiguousSingle.item]);
      }
      setAmbiguousSingle(null);
    } catch (error) {
      const requestId =
        error instanceof ApiError && error.requestId
          ? `（请求 ID：${error.requestId}）`
          : "";
      setWriteMessage(`权威状态暂时无法读取，请稍后再试${requestId}`);
    } finally {
      activeWriteControllers.current.delete(controller);
    }
  }

  async function saveSelectedDrafts() {
    if (hasPendingBatchWrite) {
      return;
    }
    const items = allSkus
      .filter((sku) => selectedIds.has(sku.sku_id) && draftsBySkuId[sku.sku_id])
      .map((sku) => ({
        skuId: sku.sku_id,
        expectedVersion: sku.version,
        draft: draftsBySkuId[sku.sku_id],
      }));
    if (
      items.length === 0 ||
      items.some((item) => pendingWriteSkuIds.has(item.skuId))
    ) {
      return;
    }
    const controller = new AbortController();
    activeWriteControllers.current.add(controller);
    setBatchSaving(true);
    setWriteMessage(null);
    try {
      const result = await runBatchSubmission(buildBatchSubmissionGroups(items), {
        submitGroup: (group, signal) =>
          batchUpdateSkuProductionConfigs({
            idempotencyKey: group.idempotencyKey,
            items: group.items,
            signal,
          }),
        signal: controller.signal,
      });
      setBatchResult(result);
      const succeededIds = new Set(result.succeededSkuIds);
      clearSubmittedDrafts(
        items.filter((item) => succeededIds.has(item.skuId)),
      );
      const newlyLockedIds = new Set(
        result.ambiguousGroups.flatMap((entry) =>
          entry.group.items.map((item) => item.skuId),
        ),
      );
      for (const group of result.unsubmittedGroups) {
        for (const item of group.items) {
          newlyLockedIds.add(item.skuId);
        }
      }
      if (editingSkuId && newlyLockedIds.has(editingSkuId)) {
        setEditingSkuId(null);
      }
      if (result.succeededSkuIds.length > 0) {
        await queryClient.invalidateQueries({
          queryKey: productionQueryKeys.productSkus(productId),
        });
      }
    } catch (error) {
      const requestId =
        error instanceof ApiError && error.requestId
          ? `（请求 ID：${error.requestId}）`
          : "";
      setWriteMessage(`批量保存暂时无法完成，未开始的分组没有提交${requestId}`);
    } finally {
      activeWriteControllers.current.delete(controller);
      setBatchSaving(false);
    }
  }

  async function openBatchConflict(failure: BatchProductionItemResponse) {
    const fallbackDraft = draftsRef.current[failure.sku_id];
    if (!fallbackDraft) {
      setWriteMessage("本地草稿已不可用，请重新读取页面后处理");
      return;
    }
    const controller = new AbortController();
    activeWriteControllers.current.add(controller);
    try {
      await loadAuthoritativeConflict(
        failure.sku_id,
        fallbackDraft,
        failure.current_version,
        controller.signal,
      );
    } catch (error) {
      const requestId =
        error instanceof ApiError && error.requestId
          ? `（请求 ID：${error.requestId}）`
          : "";
      setWriteMessage(`冲突后的权威配置暂时无法读取，请稍后重试${requestId}`);
    } finally {
      activeWriteControllers.current.delete(controller);
    }
  }

  async function replayAmbiguousBatchGroups() {
    if (!batchResult || batchResult.ambiguousGroups.length === 0) {
      return;
    }
    const controller = new AbortController();
    activeWriteControllers.current.add(controller);
    setBatchSaving(true);
    try {
      const groups = [
        ...batchResult.ambiguousGroups.map((entry) => entry.group),
        ...batchResult.unsubmittedGroups,
      ];
      const replay = await runBatchSubmission(groups, {
        signal: controller.signal,
        submitGroup: (group, signal) =>
          batchUpdateSkuProductionConfigs({
            idempotencyKey: group.idempotencyKey,
            items: group.items,
            signal,
          }),
      });
      const priorConfirmedSucceeded =
        batchResult.counts.succeeded;
      const priorConfirmedFailed = batchResult.counts.failed;
      const merged: BatchSubmissionResult = {
        ...replay,
        maxExecutedGroupNumber: Math.max(
          batchResult.maxExecutedGroupNumber,
          replay.maxExecutedGroupNumber,
        ),
        counts: {
          succeeded: priorConfirmedSucceeded + replay.counts.succeeded,
          failed: priorConfirmedFailed + replay.counts.failed,
          ambiguous: replay.counts.ambiguous,
          unsubmitted: replay.counts.unsubmitted,
        },
        failedGroups: [...batchResult.failedGroups, ...replay.failedGroups],
        failedItems: [...batchResult.failedItems, ...replay.failedItems],
        failureResults: [
          ...batchResult.failureResults,
          ...replay.failureResults,
        ],
        succeededSkuIds: [
          ...batchResult.succeededSkuIds,
          ...replay.succeededSkuIds,
        ],
      };
      setBatchResult(merged);
      const replaySucceededIds = new Set(replay.succeededSkuIds);
      clearSubmittedDrafts(
        groups
          .flatMap((group) => group.items)
          .filter((item) => replaySucceededIds.has(item.skuId)),
      );
      if (replay.succeededSkuIds.length > 0) {
        await queryClient.invalidateQueries({
          queryKey: productionQueryKeys.productSkus(productId),
        });
      }
    } catch (error) {
      const requestId =
        error instanceof ApiError && error.requestId
          ? `（请求 ID：${error.requestId}）`
          : "";
      setWriteMessage(`结果待确认分组暂时无法继续确认${requestId}`);
    } finally {
      activeWriteControllers.current.delete(controller);
      setBatchSaving(false);
    }
  }

  async function retryExplicitBatchFailures() {
    if (!batchResult) {
      return;
    }
    const conflictIds = new Set(
      batchResult.failureResults
        .filter((failure) => failure.error_code === "SKU_CONFIG_VERSION_CONFLICT")
        .map((failure) => failure.sku_id),
    );
    const retryable = batchResult.failedItems.filter(
      (item) => !conflictIds.has(item.skuId),
    );
    if (retryable.length === 0) {
      return;
    }
    const controller = new AbortController();
    activeWriteControllers.current.add(controller);
    setBatchSaving(true);
    try {
      const retry = await retryFailedSubmissionItems(retryable, {
        getLatest: async (skuId) => {
          const latest = await getProductSkus({
            productId,
            signal: controller.signal,
          });
          const server = latest.skus.find((sku) => sku.sku_id === skuId);
          if (!server) {
            throw new Error("SKU unavailable");
          }
          return {
            skuId,
            expectedVersion: server.version,
            draft: draftsRef.current[skuId] ?? retryable.find((item) => item.skuId === skuId)!.draft,
          };
        },
        run: (groups) =>
          runBatchSubmission(groups, {
            submitGroup: (group, signal) =>
              batchUpdateSkuProductionConfigs({
                idempotencyKey: group.idempotencyKey,
                items: group.items,
                signal,
              }),
            signal: controller.signal,
          }),
      });
      const { result, submittedItems } = retry;
      const retriedSkuIds = new Set(retryable.map((item) => item.skuId));
      setBatchResult((current) =>
        current
          ? mergeRetriedBatchResult(current, result, retriedSkuIds)
          : result,
      );
      const succeededIds = new Set(result.succeededSkuIds);
      clearSubmittedDrafts(
        submittedItems.filter((item) => succeededIds.has(item.skuId)),
      );
      if (result.succeededSkuIds.length > 0) {
        await queryClient.invalidateQueries({
          queryKey: productionQueryKeys.productSkus(productId),
        });
      }
    } catch (error) {
      const requestId =
        error instanceof ApiError && error.requestId
          ? `（请求 ID：${error.requestId}）`
          : "";
      setWriteMessage(`失败项重试暂时无法完成，请稍后再试${requestId}`);
    } finally {
      activeWriteControllers.current.delete(controller);
      setBatchSaving(false);
    }
  }

  useEffect(() => {
    if (!hasUnsavedDrafts) {
      return;
    }

    function preventUnload(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = true;
    }

    window.addEventListener("beforeunload", preventUnload);
    return () => {
      window.removeEventListener("beforeunload", preventUnload);
    };
  }, [hasUnsavedDrafts]);

  useEffect(() => {
    if (navigationBlocker.state !== "blocked") {
      return;
    }
    if (window.confirm("当前有未保存的 SKU 草稿，确定离开吗？")) {
      navigationBlocker.proceed();
    } else {
      navigationBlocker.reset();
    }
  }, [navigationBlocker]);

  const columns: ColumnsType<ProductSku> = [
    {
      dataIndex: "supplier_sku_name_zh",
      key: "sku",
      render: (_value, sku) => (
        <Space orientation="vertical" size={2}>
          <Typography.Text strong>
            {sku.supplier_sku_name_zh ?? sku.supplier_sku_id ?? "未命名 SKU"}
          </Typography.Text>
          <Typography.Text type="secondary">
            {sku.attributes
              .map((attribute) => `${attribute.name_zh}：${attribute.value_zh}`)
              .join("；")}
          </Typography.Text>
        </Space>
      ),
      title: "SKU 与属性",
    },
    {
      key: "state",
      render: (_value, sku) => (
        <Space orientation="vertical" size={4}>
          {sku.identity_needs_review ? (
            <Tag color="warning">身份待复核</Tag>
          ) : (
            <Tag color="success">身份已确认</Tag>
          )}
          <Typography.Text>
            生命周期：{lifecycleLabel(sku.lifecycle_status)}
          </Typography.Text>
          {!sku.has_confirmed_snapshot ? (
            <Tag color="error">缺少已确认快照</Tag>
          ) : null}
          <Typography.Text>
            制作状态：{selectionLabel(sku.selection_status)}
          </Typography.Text>
        </Space>
      ),
      title: "状态",
    },
    {
      key: "blockers",
      render: (_value, sku) =>
        sku.blockers.length > 0 ? (
          <Space orientation="vertical" size={2}>
            {sku.blockers.map((blocker) => (
              <Tag color="error" key={blocker}>
                {blockerLabel(blocker)}
              </Tag>
            ))}
          </Space>
        ) : (
          <Typography.Text type="secondary">无服务端阻塞项</Typography.Text>
        ),
      title: "权威阻塞项",
    },
    {
      key: "configuration",
      render: (_value, sku) => (
        <Space orientation="vertical" size={2}>
          <Typography.Text>版本 {sku.version}</Typography.Text>
          <Typography.Text type="secondary">
            主图 {sku.quantities.main} · 场景图 {sku.quantities.scene} · 卖点图{" "}
            {sku.quantities.benefit} · 尺寸图 {sku.quantities.dimension} · 使用图{" "}
            {sku.quantities.usage} · 包装清单图 {sku.quantities.package} · 对比图{" "}
            {sku.quantities.comparison}
          </Typography.Text>
        </Space>
      ),
      title: "当前配置",
      width: 340,
    },
    {
      key: "action",
      render: (_value, sku) => (
        <Space>
          <Button
            aria-label={`配置 ${sku.supplier_sku_name_zh ?? sku.sku_id}`}
            disabled={pendingWriteSkuIds.has(sku.sku_id)}
            onClick={() => setEditingSkuId(sku.sku_id)}
            type="link"
          >
            配置
          </Button>
          <Button
            aria-label={`查看审计 ${skuDisplayName(sku, sku.sku_id)}`}
            onClick={() => setAuditedSkuId(sku.sku_id)}
            type="link"
          >
            审计
          </Button>
        </Space>
      ),
      title: "操作",
      width: 160,
    },
  ];

  if (query.isError) {
    return (
      <Alert
        action={
          safeLoadMessage(query.error) === "当前账号能力不足" ? null : (
            <Button onClick={() => void query.refetch()} size="small">
              重新加载
            </Button>
          )
        }
        title={safeLoadMessage(query.error)}
        showIcon
        type="error"
      />
    );
  }

  return (
    <Space orientation="vertical" size="large" style={{ width: "100%" }}>
      <div>
        <Typography.Title level={2}>SKU 制作配置</Typography.Title>
        <Typography.Text type="secondary">
          商品 {productId} · 当前页面最多处理 500 条 SKU
        </Typography.Text>
      </div>

      {hasUnsavedDrafts ? (
        <Alert title="有未保存的 SKU 草稿" showIcon type="warning" />
      ) : null}
      {writeMessage ? <Alert title={writeMessage} showIcon type="error" /> : null}
      {ambiguousSingle ? (
        <Alert
          action={
            <Space wrap>
              <Button
                loading={savingSkuId === ambiguousSingle.item.skuId}
                onClick={() =>
                  void submitSingleWithIdentity(
                    ambiguousSingle.item,
                    ambiguousSingle.expectedVersion,
                    ambiguousSingle.idempotencyKey,
                  )
                }
              >
                使用原请求继续确认
              </Button>
              <Button onClick={() => void resolveSingleAmbiguityByRead()}>
                放弃重放并读取权威状态
              </Button>
            </Space>
          }
          description="原请求可能已经成功；后续确认只会复用原幂等身份，不会进入普通失败项或生成新请求。"
          title="本次保存结果待确认，不能作为普通失败重新提交"
          showIcon
          type="warning"
        />
      ) : null}
      {batchResult ? (
        <Alert
          action={
            <Space wrap>
              {batchResult.ambiguousGroups.length > 0 ? (
                <Button
                  loading={batchSaving}
                  onClick={() => void replayAmbiguousBatchGroups()}
                >
                  使用原请求继续确认待确认分组
                </Button>
              ) : null}
              {batchResult.failedItems.some(
                (item) =>
                  !batchResult.failureResults.some(
                    (failure) =>
                      failure.sku_id === item.skuId &&
                      failure.error_code === "SKU_CONFIG_VERSION_CONFLICT",
                  ),
              ) ? (
                <Button
                  loading={batchSaving}
                  onClick={() => void retryExplicitBatchFailures()}
                >
                  仅重试失败项
                </Button>
              ) : null}
            </Space>
          }
          description={
            batchResult.counts.ambiguous > 0
              ? "结果待确认分组可能已经成功；只能复用原幂等身份继续确认，不能进入普通失败项。"
              : undefined
          }
          title={`分组顺序保存结果：成功 ${batchResult.counts.succeeded}，失败 ${batchResult.counts.failed}，结果待确认 ${batchResult.counts.ambiguous}，未提交 ${batchResult.counts.unsubmitted}。各组独立处理，不保证跨组原子成功。`}
          showIcon
          type={
            batchResult.counts.failed > 0 || batchResult.counts.ambiguous > 0
              ? "warning"
              : "success"
          }
        />
      ) : null}
      {batchResult &&
      (batchResult.failedGroups.length > 0 ||
        batchResult.failureResults.length > 0) ? (
        <Card title="失败明细">
          <Space orientation="vertical" size="small" style={{ width: "100%" }}>
            {batchResult.failedGroups.map((group) => (
              <Typography.Text key={`group-${group.groupNumber}`}>
                第 {group.groupNumber} 组（{group.itemCount} 项）：请求未完成，请先读取最新状态再重试
              </Typography.Text>
            ))}
            {batchResult.failureResults.map((failure) => {
              const sku = allSkus.find(
                (item) => item.sku_id === failure.sku_id,
              );
              const label = skuDisplayName(sku, failure.sku_id);
              return (
                <Space key={failure.sku_id} wrap>
                  <Typography.Text>
                    {label}：{batchFailureReason(failure.error_code)}
                  </Typography.Text>
                  {failure.error_code === "SKU_CONFIG_VERSION_CONFLICT" ? (
                    <Button
                      aria-label={`处理冲突 ${label}`}
                      onClick={() => void openBatchConflict(failure)}
                      size="small"
                    >
                      处理冲突
                    </Button>
                  ) : null}
                </Space>
              );
            })}
          </Space>
        </Card>
      ) : null}

      <Card>
        <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
          <Input.Search
            allowClear
            aria-label="按 SKU 属性筛选"
            onChange={(event) => setAttributeFilter(event.target.value)}
            placeholder="输入属性名称或属性值"
            value={attributeFilter}
          />
          <Space wrap>
            <Typography.Text>筛选命中 {filteredSkus.length} 条</Typography.Text>
            <Typography.Text>已选 {selectedRowKeys.length} 条</Typography.Text>
            <Button
              disabled={filteredSkus.length === 0}
              onClick={() =>
                setSelectedRowKeys((current) => {
                  const next = new Set(current.map(String));
                  for (const sku of filteredSkus) {
                    next.add(sku.sku_id);
                  }
                  return [...next];
                })
              }
            >
              全选筛选结果
            </Button>
            <Button
              disabled={
                hasPendingBatchWrite ||
                hasSelectedPendingDraft ||
                !allSkus.some(
                  (sku) => selectedIds.has(sku.sku_id) && draftsBySkuId[sku.sku_id],
                )
              }
              loading={batchSaving}
              onClick={() => void saveSelectedDrafts()}
              type="primary"
            >
              保存已选草稿
            </Button>
          </Space>
        </Space>
      </Card>

      <Table<ProductSku>
        columns={columns}
        dataSource={filteredSkus}
        loading={query.isPending}
        locale={{ emptyText: <Empty description="暂无匹配 SKU" /> }}
        pagination={{
          defaultPageSize: PAGE_SIZE,
          hideOnSinglePage: true,
          pageSize: PAGE_SIZE,
          showSizeChanger: false,
        }}
        rowKey="sku_id"
        rowSelection={{
          onChange: (keys) => setSelectedRowKeys(keys),
          preserveSelectedRowKeys: true,
          selectedRowKeys: [...selectedIds],
        }}
      />

      <ProductionConfigDrawer
        draft={editingDraft}
        onChange={(nextDraft) => {
          if (!editingSku || pendingWriteSkuIds.has(editingSku.sku_id)) {
            return;
          }
          setDraftsBySkuId((current) => ({
            ...current,
            [editingSku.sku_id]: nextDraft,
          }));
        }}
        onClose={() => setEditingSkuId(null)}
        onSave={() => {
          if (editingSku && editingDraft) {
            void saveSingle({
              skuId: editingSku.sku_id,
              expectedVersion: editingSku.version,
              draft: editingDraft,
            });
          }
        }}
        open={editingSku !== null}
        saving={savingSkuId === editingSku?.sku_id}
        sku={editingSku}
      />
      {conflict ? (
        <ConflictResolutionDrawer
          conflictHintVersion={conflict.hintVersion}
          draft={conflict.draft}
          onClose={() => setConflict(null)}
          onResubmit={() =>
            void saveSingle(
              {
                skuId: conflict.server.sku_id,
                expectedVersion: conflict.server.version,
                draft: conflict.draft,
              },
              conflict.server.version,
            )
          }
          onUseServer={() => {
            clearDrafts([conflict.server.sku_id]);
            setConflict(null);
            setEditingSkuId(null);
          }}
          open
          server={conflict.server}
        />
      ) : null}
      <AuditDrawer
        entityId={auditedSku?.sku_id ?? ""}
        entityLabel={
          auditedSku
            ? skuDisplayName(auditedSku, auditedSku.sku_id)
            : "SKU"
        }
        entityType="sku_production_config"
        onClose={() => setAuditedSkuId(null)}
        open={auditedSku !== null}
      />
    </Space>
  );
}
