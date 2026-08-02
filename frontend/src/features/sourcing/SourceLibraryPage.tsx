import { useQuery } from "@tanstack/react-query";
import { Alert, Card, Empty, Image, Space, Statistic, Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Link } from "react-router";

import { CapabilityImplementationNotice } from "@/app-shell/CapabilityImplementationNotice";
import { listIntakeCandidates, type IntakeCandidate } from "@/features/merchandising/api";
import { WorkflowNavigator } from "@/features/merchandising/WorkflowNavigator";

const { Paragraph, Text, Title } = Typography;

export function SourceLibraryPage() {
  const query = useQuery({
    queryKey: ["source-product-library"],
    queryFn: ({ signal }) => listIntakeCandidates(signal),
  });
  const items = query.data?.items ?? [];
  const columns: ColumnsType<IntakeCandidate> = [
    {
      title: "来源商品",
      render: (_, item) => (
        <Space size={12} align="center">
          <Image
            src={item.thumbnail_url ?? undefined}
            width={56}
            height={56}
            preview={false}
            alt={`${item.title}商品图`}
            fallback="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='56' height='56'%3E%3Crect width='100%25' height='100%25' rx='8' fill='%23edf1f5'/%3E%3Ctext x='50%25' y='52%25' dominant-baseline='middle' text-anchor='middle' fill='%23718191' font-size='9'%3E暂无图片%3C/text%3E%3C/svg%3E"
          />
          <Space orientation="vertical" size={0}>
            <Text strong>{item.title || `1688 商品 ${item.supplier_product_id}`}</Text>
            <Text type="secondary">1688 商品 ID：{item.supplier_product_id}</Text>
          </Space>
        </Space>
      ),
    },
    { title: "SKU", dataIndex: "sku_count", width: 90 },
    {
      title: "快照状态",
      width: 140,
      render: (_, item) => item.confirmed_at
        ? <Tag color="success">已确认不可变快照</Tag>
        : <Tag color="warning">待确认</Tag>,
    },
    {
      title: "标准化状态",
      width: 130,
      render: (_, item) => item.claimed
        ? <Tag color="blue">已认领</Tag>
        : <Tag>待认领</Tag>,
    },
    {
      title: "下一步",
      width: 140,
      render: (_, item) => item.claimed
        ? <Link to={`../../products/master${item.claimed_master_product_id ? `?productId=${item.claimed_master_product_id}&origin=link&panel=overview` : ""}`}>打开智能编辑</Link>
        : <Link to={`../../products/intake?sourceProductId=${item.source_product_id}&snapshotId=${item.snapshot_id}&origin=link`}>认领并进入智能编辑</Link>,
    },
  ];

  return (
    <main style={{ padding: 24, width: "100%" }}>
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Text type="secondary">选品与货源 / 货源资产</Text>
          <Title level={2} style={{ margin: "6px 0" }}>货源商品库</Title>
          <Paragraph type="secondary">
            查看已进入光序 ERP 的来源商品、最新不可变快照和标准化去向。来源商品保留原始事实，不直接覆盖企业标准商品。
          </Paragraph>
        </div>
        <CapabilityImplementationNotice capabilityId="source-hub-024" />
        <WorkflowNavigator current="DISCOVERY" origin="link" />
        <Alert
          showIcon
          type="info"
          title="来源事实与标准商品分层保存"
          description="本页读取真实 SourceProduct 与快照索引；供应商档案、历史价格曲线和多平台货源筛选仍会在后续里程碑完善。"
        />
        <Card>
          <Space size={40} wrap>
            <Statistic title="来源商品" value={query.data?.total ?? 0} />
            <Statistic title="待标准化" value={items.filter((item) => !item.claimed).length} />
            <Statistic title="已认领" value={items.filter((item) => item.claimed).length} />
          </Space>
        </Card>
        <Table
          columns={columns}
          dataSource={items}
          loading={query.isLoading}
          locale={{ emptyText: <Empty description="尚无来源商品；请先创建并完成采集任务" /> }}
          pagination={{ pageSize: 20 }}
          rowKey="source_product_id"
        />
      </Space>
    </main>
  );
}
