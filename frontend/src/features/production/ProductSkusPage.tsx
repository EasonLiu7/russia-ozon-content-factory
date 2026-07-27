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

import { ApiError } from "@/shared/api/errors";

import {
  batchUpdateSkuProductionConfigs,
  getProductSkus,
  updateSkuProductionConfig,
} from "./api";
import {
  buildBatchSubmissionGroups,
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
      attribute.name.toLocaleLowerCase().includes(normalizedFilter) ||
      attribute.value.toLocaleLowerCase().includes(normalizedFilter),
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
  const [batchSaving, setBatchSaving] = useState(false);
  const [batchResult, setBatchResult] = useState<BatchSubmissionResult | null>(null);
  const [writeMessage, setWriteMessage] = useState<string | null>(null);
  const [conflict, setConflict] = useState<{
    draft: ProductionDraft;
    hintVersion: number | null;
    server: ProductSku;
  } | null>(null);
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
  const normalizedFilter = attributeFilter.trim().toLocaleLowerCase();
  const filteredSkus = useMemo(
    () => allSkus.filter((sku) => includesFilter(sku, normalizedFilter)),
    [allSkus, normalizedFilter],
  );
  const selectedIds = useMemo(
    () => new Set(selectedRowKeys.map(String)),
    [selectedRowKeys],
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

  async function saveSingle(
    item: ProductionSubmissionItem,
    expectedVersion = item.expectedVersion,
  ) {
    const key = crypto.randomUUID();
    const controller = new AbortController();
    activeWriteControllers.current.add(controller);
    setSavingSkuId(item.skuId);
    setWriteMessage(null);
    try {
      const request = () =>
        updateSkuProductionConfig({
          idempotencyKey: key,
          item: { ...item, expectedVersion },
          signal: controller.signal,
        });
      try {
        await request();
      } catch (error) {
        if (error instanceof TypeError) {
          await request();
        } else {
          throw error;
        }
      }
      clearDrafts([item.skuId]);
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

  async function saveSelectedDrafts() {
    const items = allSkus
      .filter((sku) => selectedIds.has(sku.sku_id) && draftsBySkuId[sku.sku_id])
      .map((sku) => ({
        skuId: sku.sku_id,
        expectedVersion: sku.version,
        draft: draftsBySkuId[sku.sku_id],
      }));
    if (items.length === 0) {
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
      clearDrafts(result.succeededSkuIds);
      if (result.succeededSkuIds.length > 0) {
        await queryClient.invalidateQueries({
          queryKey: productionQueryKeys.productSkus(productId),
        });
      }
      const conflictResult = result.failureResults.find(
        (failure) => failure.error_code === "SKU_CONFIG_VERSION_CONFLICT",
      );
      const conflictItem = conflictResult
        ? items.find((item) => item.skuId === conflictResult.sku_id)
        : undefined;
      if (conflictResult && conflictItem) {
        await loadAuthoritativeConflict(
          conflictItem.skuId,
          conflictItem.draft,
          conflictResult.current_version,
          controller.signal,
        );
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
      const result = await retryFailedSubmissionItems(retryable, {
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
      setBatchResult(result);
      clearDrafts(result.succeededSkuIds);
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
              .map((attribute) => `${attribute.name}：${attribute.value}`)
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
        <Button
          aria-label={`配置 ${sku.supplier_sku_name_zh ?? sku.sku_id}`}
          onClick={() => setEditingSkuId(sku.sku_id)}
          type="link"
        >
          配置
        </Button>
      ),
      title: "操作",
      width: 96,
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
      {batchResult ? (
        <Alert
          action={
            batchResult.failedItems.some(
              (item) =>
                !batchResult.failureResults.some(
                  (failure) =>
                    failure.sku_id === item.skuId &&
                    failure.error_code === "SKU_CONFIG_VERSION_CONFLICT",
                ),
            ) ? (
              <Button loading={batchSaving} onClick={() => void retryExplicitBatchFailures()}>
                仅重试失败项
              </Button>
            ) : null
          }
          title={`分组顺序保存结果：成功 ${batchResult.counts.succeeded}，失败 ${batchResult.counts.failed}，未提交 ${batchResult.counts.unsubmitted}。各组独立处理，不保证跨组原子成功。`}
          showIcon
          type={batchResult.counts.failed > 0 ? "warning" : "success"}
        />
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
          if (!editingSku) {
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
    </Space>
  );
}
