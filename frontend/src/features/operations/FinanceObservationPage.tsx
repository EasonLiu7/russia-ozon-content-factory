import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert, Button, Card, Col, Empty, Flex, Row, Space, Statistic, Table, Typography, message,
} from "antd";
import { RefreshCw } from "lucide-react";

import {
  getFinanceSummary, requestOzonFinanceSync, type FinanceTransaction,
} from "./api";

const queryKey = ["operations", "finance"] as const;
const money = (value: string) =>
  new Intl.NumberFormat("zh-CN", { style: "currency", currency: "RUB" }).format(Number(value));

export function FinanceObservationPage() {
  const queryClient = useQueryClient();
  const [messageApi, contextHolder] = message.useMessage();
  const summary = useQuery({ queryKey, queryFn: ({ signal }) => getFinanceSummary(signal) });
  const sync = useMutation({
    mutationFn: requestOzonFinanceSync,
    onSuccess: async () => {
      await messageApi.success("财务只读同步已进入队列");
      await queryClient.invalidateQueries({ queryKey });
    },
    onError: () => void messageApi.error("同步任务创建失败"),
  });
  const data = summary.data ?? {
    transactions: [], gross_sales: "0", commission_total: "0",
    platform_net_result: "0", transaction_count: 0, latest_observed_at: null,
  };
  return (
    <main style={{ padding: 24, width: "100%" }}>
      {contextHolder}
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <Flex justify="space-between" align="flex-start" gap={16} wrap>
          <div>
            <Typography.Title level={2} style={{ marginBottom: 4 }}>收入、费用与平台结算</Typography.Title>
            <Typography.Text type="secondary">查看 Ozon 财务流水、销售应计、佣金与平台净结算结果。</Typography.Text>
          </div>
          <Button type="primary" icon={<RefreshCw size={16} />} loading={sync.isPending} onClick={() => sync.mutate()}>
            同步近 30 天
          </Button>
        </Flex>
        <Alert
          type="warning"
          showIcon
          title="平台净结果不等于最终利润"
          description="当前尚未扣除采购成本、头程、仓储、税费和汇率损益；不得把平台净结算直接当作净利润。"
        />
        <Row gutter={[16, 16]}>
          <Col xs={12} lg={6}><Card><Statistic title="销售应计" value={Number(data.gross_sales)} precision={2} suffix="RUB" /></Card></Col>
          <Col xs={12} lg={6}><Card><Statistic title="平台佣金" value={Number(data.commission_total)} precision={2} suffix="RUB" /></Card></Col>
          <Col xs={12} lg={6}><Card><Statistic title="平台净结果" value={Number(data.platform_net_result)} precision={2} suffix="RUB" /></Card></Col>
          <Col xs={12} lg={6}><Card><Statistic title="流水笔数" value={data.transaction_count} /></Card></Col>
        </Row>
        <Card styles={{ body: { padding: 0 } }}>
          <Table<FinanceTransaction>
            rowKey="external_operation_id"
            loading={summary.isLoading}
            dataSource={data.transactions}
            locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="近 30 天暂无财务流水" /> }}
            scroll={{ x: 980 }}
            columns={[
              { title: "时间", dataIndex: "operation_at", render: (value: string | null) => value ? new Date(value).toLocaleString("zh-CN") : "—" },
              { title: "业务", dataIndex: "operation_name", render: (value: string | null, row) => value ?? row.operation_type },
              { title: "Posting", dataIndex: "external_posting_number", render: (value: string | null) => value ?? "—" },
              { title: "销售应计", dataIndex: "accruals_for_sale", render: money },
              { title: "佣金", dataIndex: "sale_commission", render: money },
              { title: "平台净额", dataIndex: "amount", render: money },
            ]}
          />
        </Card>
      </Space>
    </main>
  );
}
