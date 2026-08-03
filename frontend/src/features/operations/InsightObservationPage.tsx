import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Card, Col, Empty, Row, Space, Statistic, Table, Tag, Typography, message } from "antd";
import { RefreshCw } from "lucide-react";
import { useSearchParams } from "react-router";

import { sharedRouteViewId } from "@/app/sharedRouteFocus";

import { getInsightSummary, requestOzonInsightsSync, type InsightObservation } from "./api";

const queryKey = ["operations", "insights"] as const;
const availabilityLabel: Record<string, string> = {
  AVAILABLE: "已接通",
  REQUIRES_SUBSCRIPTION: "需要 Ozon Premium Plus",
  SEPARATE_AUTH_REQUIRED: "需要独立广告授权",
  UNAVAILABLE: "当前不可用",
};
const availabilitySourceLabel: Record<string, string> = {
  ADVERTISING: "广告授权",
  ANALYTICS: "流量分析数据",
  QUESTIONS: "问答数据",
  REVIEWS: "评价数据",
  STORE_HEALTH: "店铺健康数据",
};

const insightViews = {
  "orders-after-sales-081": {
    availabilitySources: ["REVIEWS", "QUESTIONS"],
    description: "真实读取评价与问答；未授权能力会明确标记，不生成模拟数据。",
    sourceTypes: ["REVIEW", "QUESTION"],
    statistics: [
      { label: "评价", sourceType: "REVIEW" },
      { label: "问答", sourceType: "QUESTION" },
    ],
    title: "评价与问答",
  },
  "store-operations-072": {
    availabilitySources: ["ADVERTISING", "ANALYTICS"],
    description: "查看广告授权状态与可读取的流量分析；未授权时不会伪造广告数据。",
    sourceTypes: ["ANALYTICS"],
    statistics: [{ label: "流量分析", sourceType: "ANALYTICS" }],
    title: "广告与流量",
  },
  "store-operations-073": {
    availabilitySources: ["STORE_HEALTH"],
    description: "查看店铺健康指标、风险信号与可读取的违规观测。",
    sourceTypes: ["STORE_HEALTH"],
    statistics: [{ label: "健康指标", sourceType: "STORE_HEALTH" }],
    title: "店铺健康与违规",
  },
} as const;

export function InsightObservationPage() {
  const [searchParams] = useSearchParams();
  const viewId = sharedRouteViewId(
    "insights",
    searchParams,
  ) as keyof typeof insightViews;
  const view = insightViews[viewId];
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
  const observations = data.observations.filter((row) =>
    view.sourceTypes.some((sourceType) => sourceType === row.source_type),
  );
  return (
    <main style={{ padding: 24, width: "100%" }}>
      {contextHolder}
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <Row justify="space-between" align="middle" gutter={[16, 16]}>
          <Col>
            <Typography.Title level={2} style={{ marginBottom: 4 }}>{view.title}</Typography.Title>
            <Typography.Text type="secondary">{view.description}</Typography.Text>
          </Col>
          <Col><Button type="primary" icon={<RefreshCw size={16} />} loading={sync.isPending} onClick={() => sync.mutate()}>同步最近 30 天</Button></Col>
        </Row>
        {viewId === "store-operations-072" && <Alert type="info" showIcon title="广告使用独立授权域" description="当前 Seller API 凭证不包含广告投放权限；这里只展示授权状态，不会伪造广告数据或触发广告写入。" />}
        <Row gutter={[16, 16]}>
          {Object.entries(data.availability)
            .filter(([source]) => view.availabilitySources.some((candidate) => candidate === source))
            .map(([source, status]) => (
            <Col xs={24} sm={12} lg={6} key={source}>
              <Card><Statistic title={availabilitySourceLabel[source] ?? source} value={availabilityLabel[status] ?? status} /></Card>
            </Col>
            ))}
        </Row>
        <Row gutter={[16, 16]}>
          {view.statistics.map((statistic) => (
            <Col xs={12} lg={6} key={statistic.sourceType}>
              <Card>
                <Statistic
                  title={statistic.label}
                  value={count(statistic.sourceType)}
                />
              </Card>
            </Col>
          ))}
        </Row>
        <Card styles={{ body: { padding: 0 } }}>
          <Table<InsightObservation>
            rowKey={(row) => `${row.source_type}:${row.external_key}`}
            loading={summary.isLoading}
            dataSource={observations}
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
