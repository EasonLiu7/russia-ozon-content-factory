import { Button, Card, Drawer, Empty, Progress, Space, Table, Tabs, Tag, Typography } from "antd";
import { AlertTriangle, ArrowRight, CheckCircle2 } from "lucide-react";
import { type Key, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router";

import type { MasterProduct } from "./api";
import { BatchActionBar } from "./BatchActionBar";
import { ProductIdentity } from "./ProductIdentity";
import { ProductLifecyclePanel } from "./ProductLifecyclePanel";

type Props = {
  products: MasterProduct[];
  loading: boolean;
  total: number;
  onCreate: () => void;
  onChanged: (productId: string) => Promise<MasterProduct | null>;
  selectedProductId?: string | null;
  initialPanel?: "overview" | "sources" | "mapping" | "pricing" | "content" | "package";
  onProductSelectionChange?: (productId: string | null) => void;
};
type Stage = MasterProduct["production_summary"]["stage"];
type QueueKey = "ALL" | Stage;

const queues: Array<{ key: QueueKey; label: string }> = [
  { key: "ALL", label: "全部商品" },
  { key: "SOURCE", label: "待补货源" },
  { key: "MAPPING", label: "待补属性" },
  { key: "CONTENT", label: "待产内容" },
  { key: "PRICING", label: "待过定价" },
  { key: "REVIEW", label: "待人工审核" },
  { key: "DRY_RUN", label: "待预检" },
];
const stages: Stage[] = ["SOURCE", "MAPPING", "CONTENT", "PRICING", "REVIEW", "DRY_RUN"];
const blockerLabels: Record<string, string> = {
  PRIMARY_SOURCE_REQUIRED: "缺少主货源",
  PLATFORM_MAPPING_REQUIRED: "未完成类目属性",
  CONTENT_REQUIRED: "内容尚未就绪",
  PRICING_QUOTE_REQUIRED: "尚未完成利润测算",
  PRICING_GATE_FAILED: "利润门禁未通过",
  REVIEW_REQUIRED: "等待人工审核",
  LISTING_PACKAGE_REQUIRED: "尚未生成待刊登包",
};

export function CommercialProductWorkbench({
  products,
  loading,
  total,
  onCreate,
  onChanged,
  selectedProductId,
  initialPanel,
  onProductSelectionChange,
}: Props) {
  const { organizationSlug, workspaceSlug, businessSpaceSlug } = useParams();
  const workspace = workspaceSlug ?? businessSpaceSlug;
  const [queue, setQueue] = useState<QueueKey>("ALL");
  const [selectedId, setSelectedId] = useState<string | null>(selectedProductId ?? null);
  const [selectedProductIds, setSelectedProductIds] = useState<Key[]>([]);

  useEffect(() => {
    if (selectedId && !products.some((product) => product.id === selectedId)) {
      setSelectedId(null);
    }
  }, [products, selectedId]);

  useEffect(() => {
    setSelectedId(selectedProductId ?? null);
  }, [selectedProductId]);

  const selectProduct = (productId: string | null) => {
    setSelectedId(productId);
    onProductSelectionChange?.(productId);
  };

  const visibleProducts = useMemo(
    () => queue === "ALL" ? products : products.filter((product) => product.production_summary.stage === queue),
    [products, queue],
  );
  const selected = products.find((product) => product.id === selectedId) ?? null;
  const blockedCount = products.filter((product) => product.production_summary.blockers.length > 0).length;
  const readyCount = products.filter((product) => product.readiness.listing_ready).length;

  return (
    <main className="gx-product-production-page">
      <header className="gx-product-production-header">
        <div>
          <Typography.Text type="secondary">产品 / 商品生产</Typography.Text>
          <Typography.Title level={2}>商品生产工作台</Typography.Title>
          <Typography.Paragraph type="secondary">
            按异常和下一动作处理商品；详情、门禁和专业操作保持在同一工作面板，不再反复跳转页面。
          </Typography.Paragraph>
        </div>
        <Space wrap>
          <div className="gx-production-kpi"><strong>{total}</strong><span>在产商品</span></div>
          <div className="gx-production-kpi gx-production-kpi--warning"><strong>{blockedCount}</strong><span>待处理异常</span></div>
          <div className="gx-production-kpi gx-production-kpi--success"><strong>{readyCount}</strong><span>刊登就绪</span></div>
          <Button type="primary" size="large" onClick={onCreate}>创建标准商品</Button>
        </Space>
      </header>

      <Tabs
        className="gx-production-queues"
        activeKey={queue}
        onChange={(key) => setQueue(key as QueueKey)}
        items={queues.map((item) => ({
          key: item.key,
          label: `${item.label} ${item.key === "ALL" ? products.length : products.filter((product) => product.production_summary.stage === item.key).length}`,
        }))}
      />

      <div className="gx-production-layout">
        <div className="gx-production-list-column">
          <BatchActionBar
            selectedProductIds={selectedProductIds.map(String)}
            onClear={() => setSelectedProductIds([])}
            onFinished={() => { for (const id of selectedProductIds.map(String)) void onChanged(id); }}
          />
          <Card className="gx-production-list" styles={{ body: { padding: 0 } }}>
          <Table<MasterProduct>
            rowKey="id"
            loading={loading}
            dataSource={visibleProducts}
            pagination={{ pageSize: 20, showSizeChanger: false }}
            rowClassName={(product) => product.id === selectedId ? "gx-production-row--selected" : ""}
            onRow={(product) => ({ onClick: () => selectProduct(product.id) })}
            rowSelection={{ selectedRowKeys: selectedProductIds, onChange: setSelectedProductIds, preserveSelectedRowKeys: true }}
            locale={{ emptyText: <Empty description="当前队列没有商品" /> }}
            scroll={{ x: 980 }}
            columns={[
              { title: "商品", key: "product", width: 350, render: (_, product) => <ProductIdentity product={product} /> },
              {
                title: "当前环节", key: "stage", width: 170,
                render: (_, product) => (
                  <Space orientation="vertical" size={4}>
                    <Typography.Text strong>{product.production_summary.stage_label}</Typography.Text>
                    <Progress percent={Math.round(((stages.indexOf(product.production_summary.stage) + 1) / stages.length) * 100)} showInfo={false} size="small" />
                  </Space>
                ),
              },
              {
                title: "门禁与异常", key: "blockers", width: 230,
                render: (_, product) => product.production_summary.blockers.length ? (
                  <Space orientation="vertical" size={3}>
                    {product.production_summary.blockers.slice(0, 2).map((blocker) => (
                      <Tag icon={<AlertTriangle size={12} />} color="warning" key={blocker}>{blockerLabels[blocker] ?? blocker}</Tag>
                    ))}
                  </Space>
                ) : <Tag icon={<CheckCircle2 size={12} />} color="success">当前门禁通过</Tag>,
              },
              {
                title: "经营数据", key: "metrics", width: 190,
                render: (_, product) => (
                  <Space orientation="vertical" size={2}>
                    <Typography.Text>{product.production_summary.metrics.sku_count} SKU · {product.production_summary.metrics.source_count} 货源</Typography.Text>
                    <Typography.Text type="secondary">属性 {product.production_summary.metrics.attribute_completion}% · 毛利 {product.production_summary.metrics.latest_margin_rate ?? "待测算"}</Typography.Text>
                  </Space>
                ),
              },
              {
                title: "下一动作", key: "action", fixed: "right", width: 170,
                render: (_, product) => (
                  <Button type="primary" ghost icon={<ArrowRight size={15} />} iconPlacement="end" onClick={(event) => { event.stopPropagation(); selectProduct(product.id); }}>
                    {product.production_summary.next_action.label}
                  </Button>
                ),
              },
            ]}
          />
          </Card>
        </div>

      </div>

      <Drawer
        className="gx-production-drawer"
        width="min(1120px, 92vw)"
        open={Boolean(selected)}
        onClose={() => selectProduct(null)}
        destroyOnHidden
        title={selected ? `${selected.product_code} · 商品自动化生产` : "商品自动化生产"}
      >
        <aside className="gx-production-panel" aria-label="商品生产进度">
          <div className="gx-production-panel__heading">
            <div><Typography.Text type="secondary">同页作业面板</Typography.Text><Typography.Title level={4}>商品生产进度</Typography.Title></div>
            {selected ? <Tag color="processing">{selected.production_summary.stage_label}</Tag> : null}
          </div>
          {selected ? (
            <>
              <ProductIdentity product={selected} compact />
              {selected.catalog_product_id && organizationSlug && workspace ? (
                <Space wrap aria-label="商品实体入口">
                  <Typography.Text type="secondary">实体入口</Typography.Text>
                  <Link to={`/o/${organizationSlug}/w/${workspace}/products/${encodeURIComponent(selected.catalog_product_id)}/skus`}>
                    SKU 制作配置
                  </Link>
                  <Link to={`/o/${organizationSlug}/w/${workspace}/products/${encodeURIComponent(selected.catalog_product_id)}/facts`}>
                    事实证据
                  </Link>
                </Space>
              ) : (
                <Typography.Text type="secondary">该商品尚未建立可追溯商品对象，暂不能进入 SKU 制作配置或事实证据。</Typography.Text>
              )}
              <div className="gx-production-stage-rail" aria-label="生产阶段">
                {stages.map((stage, index) => {
                  const currentIndex = stages.indexOf(selected.production_summary.stage);
                  return <span key={stage} className={index < currentIndex ? "is-complete" : index === currentIndex ? "is-current" : ""} title={queues.find((item) => item.key === stage)?.label} />;
                })}
              </div>
              <ProductLifecyclePanel
                product={selected}
                initialStep={initialPanel && initialPanel !== "overview" ? initialPanel : selected.production_summary.stage === "SOURCE" ? "sources" : selected.production_summary.stage === "MAPPING" ? "mapping" : selected.production_summary.stage === "PRICING" ? "pricing" : selected.production_summary.stage === "CONTENT" ? "content" : "package"}
                onChanged={async () => { const updated = await onChanged(selected.id); if (updated) setSelectedId(updated.id); }}
              />
            </>
          ) : <Empty description="选择商品后在这里继续生产" />}
        </aside>
      </Drawer>
    </main>
  );
}
