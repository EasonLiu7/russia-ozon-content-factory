import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Drawer,
  Empty,
  Flex,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from "antd";
import {
  BadgeCheck,
  CircleDollarSign,
  GitCompareArrows,
  PackageCheck,
  ShieldCheck,
  Store,
} from "lucide-react";
import { useState, type ReactNode } from "react";

import { listMasterProducts, type MasterProduct } from "./api";
import { ProductLifecyclePanel, type LifecycleStep } from "./ProductLifecyclePanel";

export type MerchandisingWorkflowMode =
  | "sources"
  | "mapping"
  | "pricing-simulator"
  | "pricing-gates"
  | "quality"
  | "readiness"
  | "dry-run";

type WorkflowConfig = {
  eyebrow: string;
  title: string;
  description: string;
  action: string;
  step: LifecycleStep;
  icon: ReactNode;
};

const CONFIG: Record<MerchandisingWorkflowMode, WorkflowConfig> = {
  sources: {
    eyebrow: "商品与内容 / 商品中心",
    title: "货源配对",
    description: "为标准商品维护主货源、备用货源和优先级；来源变化只生成差异，不覆盖标准商品。",
    action: "管理主备货源",
    step: "sources",
    icon: <GitCompareArrows size={18} />,
  },
  mapping: {
    eyebrow: "商品与内容 / 商品中心",
    title: "类目与属性",
    description: "读取 Ozon 真实类目契约，维护属性映射并在缺少必填属性时阻止进入待刊登池。",
    action: "配置类目与属性",
    step: "mapping",
    icon: <Store size={18} />,
  },
  "pricing-simulator": {
    eyebrow: "刊登与店铺 / 定价与利润",
    title: "利润模拟",
    description: "按 SKU 使用采购价、重量、汇率、物流和平台费率试算售价与毛利。",
    action: "开始利润试算",
    step: "pricing",
    icon: <CircleDollarSign size={18} />,
  },
  "pricing-gates": {
    eyebrow: "刊登与店铺 / 定价与利润",
    title: "价格与利润门禁",
    description: "验证最低毛利阈值；未通过门禁的商品不能进入待刊登准备池。",
    action: "执行利润门禁",
    step: "pricing",
    icon: <ShieldCheck size={18} />,
  },
  quality: {
    eyebrow: "商品与内容 / 商品中心",
    title: "商品质检与生命周期",
    description: "集中检查主货源、平台映射、内容商品包和版本状态，定位阻塞原因。",
    action: "处理质量门禁",
    step: "package",
    icon: <BadgeCheck size={18} />,
  },
  readiness: {
    eyebrow: "刊登与店铺 / 刊登作业",
    title: "刊登准备池",
    description: "聚合已完成货源、属性、利润和内容准备的商品版本，人工审核后冻结待刊登商品包。",
    action: "处理并冻结商品包",
    step: "package",
    icon: <PackageCheck size={18} />,
  },
  "dry-run": {
    eyebrow: "刊登与店铺 / 刊登作业",
    title: "刊登校验与 Dry-run",
    description: "对已冻结商品包执行 Ozon 字段级只读校验，并明确展示零写入结果。",
    action: "运行刊登校验",
    step: "package",
    icon: <ShieldCheck size={18} />,
  },
};

export function MerchandisingWorkflowPage({ mode }: { mode: MerchandisingWorkflowMode }) {
  const config = CONFIG[mode];
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<MasterProduct | null>(null);
  const products = useQuery({
    queryKey: ["merchandising", "master-products"],
    queryFn: ({ signal }) => listMasterProducts(signal),
  });
  const items = products.data?.items ?? [];
  const blocked = items.filter((item) => !item.readiness.listing_ready).length;
  const ready = items.length - blocked;
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["merchandising", "master-products"] });
  };

  return (
    <main style={{ padding: "24px clamp(18px, 3vw, 44px)", width: "100%" }}>
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Typography.Text type="secondary">{config.eyebrow}</Typography.Text>
          <Typography.Title level={2} style={{ margin: "6px 0" }}>{config.title}</Typography.Title>
          <Typography.Paragraph type="secondary" style={{ maxWidth: 900, marginBottom: 0 }}>
            {config.description}
          </Typography.Paragraph>
        </div>
        <Alert
          showIcon
          type="info"
          title="真实业务入口"
          description="页面读取当前组织与业务空间的真实商品数据；Ozon 只执行查询和 dry-run，不调用商品写入接口。"
        />
        <Flex gap={16} wrap>
          <Card style={{ minWidth: 210, flex: 1 }}>
            <Statistic title="标准商品" value={items.length} prefix={config.icon} />
          </Card>
          <Card style={{ minWidth: 210, flex: 1 }}>
            <Statistic title="已具备冻结商品包" value={ready} prefix={<PackageCheck size={18} />} />
          </Card>
          <Card style={{ minWidth: 210, flex: 1 }}>
            <Statistic title="仍有门禁未通过" value={blocked} prefix={<ShieldCheck size={18} />} />
          </Card>
        </Flex>
        <Card styles={{ body: { padding: 0 } }}>
          <Table<MasterProduct>
            rowKey="id"
            loading={products.isLoading}
            dataSource={items}
            scroll={{ x: 980 }}
            pagination={{ pageSize: 20, showSizeChanger: false }}
            locale={{ emptyText: <Empty description="暂无标准商品，请先从商品认领与标准化入口建档" /> }}
            columns={[
              {
                title: "标准商品",
                key: "product",
                width: 270,
                render: (_, item) => (
                  <div>
                    <Typography.Text strong>{item.name}</Typography.Text><br />
                    <Typography.Text type="secondary">{item.product_code}</Typography.Text>
                  </div>
                ),
              },
              {
                title: "SKU",
                key: "sku",
                width: 100,
                render: (_, item) => item.variants.length,
              },
              {
                title: "主货源 / 备用",
                key: "sources",
                width: 220,
                render: (_, item) => {
                  const primary = item.sources.find((source) => source.is_primary);
                  return (
                    <Space orientation="vertical" size={2}>
                      <span>{primary?.supplier_name ?? primary?.external_id ?? "未绑定主货源"}</span>
                      <Typography.Text type="secondary">
                        {Math.max(item.sources.length - (primary ? 1 : 0), 0)} 个备用货源
                      </Typography.Text>
                    </Space>
                  );
                },
              },
              {
                title: "平台适配",
                key: "mapping",
                width: 150,
                render: (_, item) => item.readiness.mapped_platforms.length
                  ? item.readiness.mapped_platforms.map((platform) => <Tag color="blue" key={platform}>{platform}</Tag>)
                  : <Tag>未映射</Tag>,
              },
              {
                title: "当前门禁",
                key: "gate",
                width: 170,
                render: (_, item) => (
                  <Tag color={item.readiness.listing_ready ? "success" : "warning"}>
                    {item.readiness.listing_ready ? "已冻结待刊登包" : "仍有门禁未通过"}
                  </Tag>
                ),
              },
              {
                title: "操作",
                key: "action",
                width: 190,
                fixed: "right",
                render: (_, item) => <Button type="link" onClick={() => setSelected(item)}>{config.action}</Button>,
              },
            ]}
          />
        </Card>
      </Space>
      <Drawer
        title={selected ? `${config.title} · ${selected.name}` : config.title}
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        size="large"
        destroyOnHidden
      >
        {selected ? (
          <ProductLifecyclePanel
            key={`${selected.id}-${config.step}`}
            product={selected}
            initialStep={config.step}
            onChanged={refresh}
          />
        ) : null}
      </Drawer>
    </main>
  );
}
