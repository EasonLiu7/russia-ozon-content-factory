import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Card, Col, Empty, Row, Space, Statistic, Table, Tag, Typography, message } from "antd";
import { RefreshCw } from "lucide-react";

import { getInsightSummary, requestOzonInsightsSync, type InsightObservation } from "./api";

const queryKey = ["operations", "insights"] as const;
const availabilityLabel: Record<string, string> = {
  AVAILABLE: "已接通",
  REQUIRES_SUBSCRIPTION: "需要 Ozon Premium Plus",
  SEPARATE_AUTH_REQUIRED: "需要独立广告授权",
  UNAVAILABLE: "当前不可用",
};

export function InsightObservationPage() {
  const queryClient = useQueryClient();
  const [messageApi, contextHolder] = message.useMessage();
  const summary = useQuery({ queryKey, queryFn: ({ signal }) => getInsightSummary(signal) });
  const sync = useMutation({
    mutationFn: requestOzonInsightsSync,
    onSuccess: async () => {
      await messageApi.success("洞察只读同步已进入队列");
      await queryClient.invalidateQueries({ queryKey });
    },
    onError: () => void messageApi.error("同步任务创建失败"),
  });
  const data = summary.data ?? { availability: {}, observations: [], latest_observed_at: null };
  const count = (source: string) => data.observations.filter((row) => row.source_type === source).length;
  return (
    <main style={{ padding: 24, width: "100%" }}>
      {contextHolder}
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <Row justify="space-between" align="middle" gutter={[16, 16]}>
          <Col>
            <Typography.Title level={2} style={{ marginBottom: 4 }}>店铺洞察与买家互动</Typography.Title>
            <Typography.Text type="secondary">真实读取评价、问答、健康度和经营分析；未授权能力会明确标记，不生成模拟数据。</Typography.Text>
          </Col>
          <Col><Button type="primary" icon={<RefreshCw size={16} />} loading={sync.isPending} onClick={() => sync.mutate()}>同步最近 30 天</Button></Col>
        </Row>
        <Alert type="info" showIcon title="广告使用独立授权域" description="当前 Seller API 凭证不包含广告投放权限；这里只展示授权状态，不会伪造广告数据或触发广告写入。" />
        <Row gutter={[16, 16]}>
          {Object.entries(data.availability).map(([source, status]) => (
            <Col xs={24} sm={12} lg={6} key={source}>
              <Card><Statistic title={source} value={availabilityLabel[status] ?? status} /></Card>
            </Col>
          ))}
        </Row>
        <Row gutter={[16, 16]}>
          <Col xs={12} lg={6}><Card><Statistic title="评价" value={count("REVIEW")} /></Card></Col>
          <Col xs={12} lg={6}><Card><Statistic title="问答" value={count("QUESTION")} /></Card></Col>
          <Col xs={12} lg={6}><Card><Statistic title="健康指标" value={count("STORE_HEALTH")} /></Card></Col>
          <Col xs={12} lg={6}><Card><Statistic title="分析记录" value={count("ANALYTICS")} /></Card></Col>
        </Row>
        <Card styles={{ body: { padding: 0 } }}>
          <Table<InsightObservation>
            rowKey={(row) => `${row.source_type}:${row.external_key}`}
            loading={summary.isLoading}
            dataSource={data.observations}
            locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无可读取的洞察记录" /> }}
            columns={[
              { title: "来源", dataIndex: "source_type", render: (value: string) => <Tag>{value}</Tag> },
              { title: "指标 / 内容", dataIndex: "label" },
              { title: "状态", dataIndex: "status", render: (value: string | null) => value ?? "—" },
              { title: "数值", dataIndex: "numeric_value", render: (value: string | null) => value ?? "—" },
              { title: "观测时间", dataIndex: "observed_at", render: (value: string) => new Date(value).toLocaleString("zh-CN") },
            ]}
          />
        </Card>
      </Space>
    </main>
  );
}
