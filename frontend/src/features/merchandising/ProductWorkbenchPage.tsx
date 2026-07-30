import { useQuery } from "@tanstack/react-query";
import {
  Button,
  Card,
  Descriptions,
  Drawer,
  Empty,
  Flex,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from "antd";
import { Boxes, CircleDollarSign, PackageCheck } from "lucide-react";
import { useState } from "react";

import { listMasterProducts, type MasterProduct } from "./api";

export function ProductWorkbenchPage() {
  const [selected, setSelected] = useState<MasterProduct | null>(null);
  const products = useQuery({
    queryKey: ["merchandising", "master-products"],
    queryFn: ({ signal }) => listMasterProducts(signal),
  });
  const items = products.data?.items ?? [];
  const ready = items.filter((item) => item.readiness.listing_ready).length;

  return (
    <main style={{ padding: "24px clamp(16px, 3vw, 40px)", width: "100%" }}>
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Typography.Text type="secondary">商品与内容 / 标准商品中台</Typography.Text>
          <Typography.Title level={2} style={{ margin: "6px 0" }}>标准商品与待刊登商品包</Typography.Title>
          <Typography.Paragraph type="secondary" style={{ maxWidth: 760 }}>
            用平台无关的 SPU/SKU 串联 1688 与自有供应链、类目属性、成本定价、智能内容和多平台刊登准备。
          </Typography.Paragraph>
        </div>
        <Flex gap={16} wrap>
          <Card style={{ minWidth: 200, flex: 1 }}><Statistic title="标准 SPU" value={products.data?.total ?? 0} prefix={<Boxes size={18} />} /></Card>
          <Card style={{ minWidth: 200, flex: 1 }}><Statistic title="标准 SKU" value={items.reduce((total, item) => total + item.variants.length, 0)} prefix={<CircleDollarSign size={18} />} /></Card>
          <Card style={{ minWidth: 200, flex: 1 }}><Statistic title="待刊登包已就绪" value={ready} prefix={<PackageCheck size={18} />} /></Card>
        </Flex>
        <Card styles={{ body: { padding: 0 } }}>
          <Table<MasterProduct>
            rowKey="id"
            loading={products.isLoading}
            dataSource={items}
            scroll={{ x: 980 }}
            pagination={{ pageSize: 20, showSizeChanger: false }}
            locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="尚未创建标准商品" /> }}
            columns={[
              { title: "商品", key: "name", width: 260, render: (_, item) => <div><Typography.Text strong>{item.name}</Typography.Text><br /><Typography.Text type="secondary">{item.product_code} · {item.brand ?? "无品牌"}</Typography.Text></div> },
              { title: "SKU", key: "skus", width: 240, render: (_, item) => <Space wrap>{item.variants.map((variant) => <Tag key={variant.id}>{variant.sku_code}</Tag>)}</Space> },
              { title: "主货源", key: "source", width: 170, render: (_, item) => item.sources.find((source) => source.is_primary)?.supplier_name ?? <Tag>待绑定</Tag> },
              { title: "平台适配", key: "platforms", width: 160, render: (_, item) => <Space>{item.readiness.mapped_platforms.map((platform) => <Tag color="blue" key={platform}>{platform}</Tag>)}</Space> },
              { title: "刊登准备", key: "ready", width: 150, render: (_, item) => <Tag color={item.readiness.listing_ready ? "success" : "warning"}>{item.readiness.listing_ready ? "待刊登包已就绪" : "仍有阻塞项"}</Tag> },
              { title: "操作", key: "action", width: 150, fixed: "right", render: (_, item) => <Button type="link" onClick={() => setSelected(item)}>查看商品全链路</Button> },
            ]}
          />
        </Card>
      </Space>
      <Drawer title={selected?.name} size="large" open={selected !== null} onClose={() => setSelected(null)}>
        {selected ? <Space orientation="vertical" size={20} style={{ width: "100%" }}>
          <div><Typography.Title level={4}>货源与平台映射</Typography.Title>{selected.sources.map((source) => <Card size="small" key={source.id}>{source.source_type} · {source.supplier_name ?? source.external_id}{source.purchase_price ? ` · ${source.purchase_price} ${source.currency}` : ""}</Card>)}</div>
          <Descriptions column={1} bordered size="small" items={[
            { key: "status", label: "生命周期", children: selected.status },
            { key: "platforms", label: "目标平台", children: selected.readiness.mapped_platforms.join("、") || "待配置" },
            { key: "version", label: "主数据版本", children: `v${selected.row_version}` },
            { key: "revisions", label: "审计修订", children: `${selected.revisions.length} 条` },
          ]} />
        </Space> : null}
      </Drawer>
    </main>
  );
}
