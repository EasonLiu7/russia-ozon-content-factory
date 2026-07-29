import { Alert, Button, Card, Col, Row, Statistic, Table, Tabs, Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { getBillingOverview } from "./api";

const labels = {
  export: "导出",
  frozen: "冻结版本",
  generated: "生成内容",
  original: "原始素材",
} as const;

type BillingSection = "subscription" | "ai" | "storage";

export function BillingOverviewPage({
  initialSection = "subscription",
}: {
  initialSection?: BillingSection;
}) {
  const [activeSection, setActiveSection] =
    useState<BillingSection>(initialSection);
  useEffect(() => setActiveSection(initialSection), [initialSection]);
  const overview = useQuery({
    queryFn: getBillingOverview,
    queryKey: ["billing", "overview"],
  });
  if (overview.isPending) {
    return <Typography.Text>正在加载会员与资源账本…</Typography.Text>;
  }
  if (!overview.data) {
    return <Alert title="会员与资源数据暂不可用" showIcon type="error" />;
  }
  const data = overview.data;
  return (
    <main aria-labelledby="billing-title">
      <Typography.Title id="billing-title" level={2}>
        会员与资源中心
      </Typography.Title>
      <Alert
        title="当前为非生产账本预览，不会产生扣费、充值或支付"
        showIcon
        type="info"
      />
      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col lg={8} xs={24}>
          <Card title="软件会员">
            <Statistic title="方案" value={data.subscription.plan_code} />
            <Tag color="blue">{data.subscription.status}</Tag>
          </Card>
        </Col>
        <Col lg={8} xs={24}>
          <Card title="AI 资源">
            <Statistic
              title="账本余额（微单位）"
              value={data.ai_resource.balance_microunits}
            />
          </Card>
        </Col>
        <Col lg={8} xs={24}>
          <Card title="存储资源">
            <Statistic
              title="累计 byte-seconds"
              value={data.storage_resource.total_byte_seconds}
            />
          </Card>
        </Col>
      </Row>
      <Tabs
        activeKey={activeSection}
        onChange={(key) => setActiveSection(key as BillingSection)}
        items={[
          {
            key: "subscription",
            label: "软件会员",
            children: (
              <Card>
                <p>价格版本：{data.subscription.price_version}</p>
                <p>金额快照：{data.subscription.amount_microunits} 微单位</p>
                <Button disabled>升级会员（尚未开放）</Button>
              </Card>
            ),
          },
          {
            key: "ai",
            label: "AI 资源明细",
            children: (
              <>
                <Button disabled>充值 AI 资源（尚未开放）</Button>
                <Table
                  dataSource={data.ai_resource.entries}
                  pagination={false}
                  rowKey="id"
                  columns={[
                    { dataIndex: "kind", title: "类型" },
                    { dataIndex: "amount_microunits", title: "微单位" },
                    { dataIndex: "price_version", title: "价格版本" },
                  ]}
                />
              </>
            ),
          },
          {
            key: "storage",
            label: "存储资源明细",
            children: (
              <>
                <Button disabled>购买存储（尚未开放）</Button>
                <Table
                  dataSource={Object.entries(data.storage_resource.by_category).map(
                    ([category, value]) => ({ category, value }),
                  )}
                  pagination={false}
                  rowKey="category"
                  columns={[
                    {
                      dataIndex: "category",
                      title: "分类",
                      render: (value: keyof typeof labels) => labels[value],
                    },
                    { dataIndex: "value", title: "byte-seconds" },
                  ]}
                />
              </>
            ),
          },
        ]}
      />
    </main>
  );
}
