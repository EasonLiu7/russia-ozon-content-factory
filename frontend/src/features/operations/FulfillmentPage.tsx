import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Flex,
  Row,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from "antd";
import { RefreshCw } from "lucide-react";
import { useLocation, useSearchParams } from "react-router";

import { sharedRouteViewId } from "@/app/sharedRouteFocus";

import {
  getFulfillmentObservation,
  requestOzonFulfillmentSync,
  type FulfillmentOrder,
  type ReturnCase,
} from "./api";

const queryKey = ["operations", "fulfillment"] as const;
const empty = <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="近 30 天暂无数据" />;
const formatTime = (value: string | null) =>
  value
    ? new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value))
    : "—";

const orderViews = {
  "orders-after-sales-074": {
    defaultTab: "orders",
    description: "聚合 Ozon FBS/FBO 销售订单、状态、取消原因与履约进度。",
    title: "订单中心",
  },
  "orders-after-sales-083": {
    defaultTab: "returns",
    description: "聚合退货、退款状态、原因、金额及其关联订单。",
    title: "退货与退款",
  },
} as const;

export function FulfillmentPage() {
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const isFulfillmentRoute = location.pathname
    .replace(/\/+$/u, "")
    .endsWith("/fulfillment");
  const orderViewId = sharedRouteViewId(
    "orders",
    searchParams,
  ) as keyof typeof orderViews;
  const view = isFulfillmentRoute
    ? {
        defaultTab: "orders",
        description: "聚合 Ozon FBS/FBO 订单、取消、退货与退款观测。",
        title: "履约工作台",
      }
    : orderViews[orderViewId];
  const queryClient = useQueryClient();
  const [messageApi, contextHolder] = message.useMessage();
  const observation = useQuery({
    queryKey,
    queryFn: ({ signal }) => getFulfillmentObservation(signal),
  });
  const sync = useMutation({
    mutationFn: requestOzonFulfillmentSync,
    onSuccess: async () => {
      await messageApi.success("订单与售后只读同步已进入队列");
      await queryClient.invalidateQueries({ queryKey });
    },
    onError: () => void messageApi.error("同步任务创建失败"),
  });
  const data = observation.data ?? { orders: [], returns: [] };
  const cancelled = data.orders.filter(({ status }) => status.includes("cancel")).length;
  const active = data.orders.length - cancelled;

  return (
    <main style={{ padding: 24, width: "100%" }}>
      {contextHolder}
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <Flex justify="space-between" align="flex-start" gap={16} wrap>
          <div>
            <Typography.Title level={2} style={{ marginBottom: 4 }}>{view.title}</Typography.Title>
            <Typography.Text type="secondary">
              {view.description}
            </Typography.Text>
          </div>
          <Button type="primary" icon={<RefreshCw size={16} />} loading={sync.isPending} onClick={() => sync.mutate()}>
            同步近 30 天
          </Button>
        </Flex>
        <Alert type="info" showIcon title="只读运营视图" description="不会确认发货、取消订单、处理退货或执行退款。" />
        <Row gutter={[16, 16]}>
          <Col xs={12} lg={6}><Card><Statistic title="订单" value={data.orders.length} /></Card></Col>
          <Col xs={12} lg={6}><Card><Statistic title="履约中/完成" value={active} /></Card></Col>
          <Col xs={12} lg={6}><Card><Statistic title="已取消" value={cancelled} /></Card></Col>
          <Col xs={12} lg={6}><Card><Statistic title="退货/退款" value={data.returns.length} /></Card></Col>
        </Row>
        <Card>
          <Tabs key={`${isFulfillmentRoute ? "fulfillment" : orderViewId}:${view.defaultTab}`} defaultActiveKey={view.defaultTab} items={[
            {
              key: "orders",
              label: `订单 (${data.orders.length})`,
              children: <Table<FulfillmentOrder>
                rowKey="external_posting_number"
                loading={observation.isLoading}
                dataSource={data.orders}
                locale={{ emptyText: empty }}
                scroll={{ x: 1000 }}
                columns={[
                  { title: "Posting", dataIndex: "external_posting_number" },
                  { title: "模式", dataIndex: "fulfillment_mode", render: (value: string) => <Tag>{value}</Tag> },
                  { title: "状态", dataIndex: "status" },
                  { title: "子状态", dataIndex: "substatus", render: (value: string | null) => value ?? "—" },
                  { title: "取消原因", dataIndex: "cancellation_reason", render: (value: string | null) => value ?? "—" },
                  { title: "商品行", dataIndex: "products", render: (value: Array<Record<string, unknown>>) => value.length },
                  { title: "观测时间", dataIndex: "observed_at", render: formatTime },
                ]}
              />,
            },
            {
              key: "returns",
              label: `退货与退款 (${data.returns.length})`,
              children: <Table<ReturnCase>
                rowKey="external_return_id"
                dataSource={data.returns}
                locale={{ emptyText: empty }}
                scroll={{ x: 900 }}
                columns={[
                  { title: "退货 ID", dataIndex: "external_return_id" },
                  { title: "Posting", dataIndex: "external_posting_number", render: (value: string | null) => value ?? "—" },
                  { title: "状态", dataIndex: "status" },
                  { title: "原因", dataIndex: "return_reason", render: (value: string | null) => value ?? "—" },
                  { title: "退款金额", dataIndex: "refund_amount", render: (value: string | null, row) => value ? `${value} ${row.currency_code ?? ""}` : "—" },
                  { title: "退货时间", dataIndex: "return_date", render: formatTime },
                ]}
              />,
            },
          ]} />
        </Card>
      </Space>
    </main>
  );
}
