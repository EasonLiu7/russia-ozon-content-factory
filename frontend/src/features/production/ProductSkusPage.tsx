import { useQuery } from "@tanstack/react-query";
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
import { useEffect, useMemo, useState } from "react";
import { useBlocker, useParams } from "react-router-dom";

import { ApiError } from "@/shared/api/errors";

import { getProductSkus } from "./api";
import { ProductionConfigDrawer } from "./ProductionConfigDrawer";
import { createProductionDraft } from "./productionRules";
import {
  blockerLabel,
  lifecycleLabel,
  selectionLabel,
} from "./productionLabels";
import { productionQueryKeys } from "./queryKeys";
import type { ProductSku, ProductionDraft } from "./types";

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
        open={editingSku !== null}
        sku={editingSku}
      />
    </Space>
  );
}
