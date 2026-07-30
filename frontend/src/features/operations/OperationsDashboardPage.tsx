import { useQuery } from "@tanstack/react-query";
import { Alert, Card, Col, Empty, Row, Space, Statistic, Table, Tag, Typography } from "antd";

import { getOperationsDashboard } from "./api";

export function OperationsDashboardPage() {
  const dashboard = useQuery({
    queryKey: ["operations", "dashboard"],
    queryFn: ({ signal }) => getOperationsDashboard(signal),
    refetchInterval: 60_000,
  });
  const data = dashboard.data;
  const metrics = data?.metrics ?? {
    products: 0, orders: 0, returns: 0, failed_syncs: 0, low_stock: 0, platform_net_result: "0",
  };
  return (
    <main style={{ padding: 24, width: "100%" }}>
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Typography.Title level={2} style={{ marginBottom: 4 }}>经营与运营总览</Typography.Title>
          <Typography.Text type="secondary">汇总真实平台观测数据、同步新鲜度和需要人工处理的异常。</Typography.Text>
        </div>
        {dashboard.isError && <Alert type="error" showIcon title="经营总览加载失败" />}
        <Row gutter={[16, 16]}>
          <Col xs={12} lg={4}><Card><Statistic title="平台商品" value={metrics.products} /></Card></Col>
          <Col xs={12} lg={4}><Card><Statistic title="订单" value={metrics.orders} /></Card></Col>
          <Col xs={12} lg={4}><Card><Statistic title="退货" value={metrics.returns} /></Card></Col>
          <Col xs={12} lg={4}><Card><Statistic title="同步异常" value={metrics.failed_syncs} /></Card></Col>
          <Col xs={12} lg={4}><Card><Statistic title="库存风险" value={metrics.low_stock} /></Card></Col>
          <Col xs={12} lg={4}><Card><Statistic title="平台净结算" value={Number(metrics.platform_net_result)} precision={2} suffix="RUB" /></Card></Col>
        </Row>
        <Card title="统一异常中心">
          <Space orientation="vertical" style={{ width: "100%" }}>
            {data?.alerts.length ? data.alerts.map((alert) => (
              <Alert
                key={alert.code}
                type={alert.severity === "HIGH" ? "error" : "warning"}
                showIcon
                title={`${alert.title}（${alert.count}）`}
                description={alert.recommended_action}
              />
            )) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="当前没有规则命中的运营异常" />}
          </Space>
        </Card>
        <Card title="数据新鲜度" styles={{ body: { padding: 0 } }}>
          <Table
            rowKey="resource_type"
            loading={dashboard.isLoading}
            dataSource={data?.freshness ?? []}
            pagination={false}
            columns={[
              { title: "数据域", dataIndex: "resource_type" },
              { title: "状态", dataIndex: "status", render: (value: string) => <Tag color={value === "FRESH" ? "green" : "orange"}>{value === "FRESH" ? "新鲜" : "已过期"}</Tag> },
              { title: "数据水位", dataIndex: "watermark_at", render: (value: string | null) => value ? new Date(value).toLocaleString("zh-CN") : "—" },
              { title: "检查点更新时间", dataIndex: "updated_at", render: (value: string) => new Date(value).toLocaleString("zh-CN") },
            ]}
          />
        </Card>
      </Space>
    </main>
  );
}
