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
  Typography,
  message,
  type TableProps,
} from "antd";
import { RefreshCw } from "lucide-react";
import { useSearchParams } from "react-router";

import { sharedRouteViewId } from "@/app/sharedRouteFocus";

import {
  getFinanceSummary,
  requestOzonFinanceSync,
  type FinanceTransaction,
} from "./api";

const queryKey = ["operations", "finance"] as const;
const money = (value: string | number) =>
  new Intl.NumberFormat("zh-CN", { style: "currency", currency: "RUB" }).format(Number(value));
const sum = (
  rows: FinanceTransaction[],
  field: "accruals_for_sale" | "sale_commission" | "amount",
) => rows.reduce((total, row) => total + Number(row[field]), 0);
const operationTime = (value: string | null) =>
  value ? new Date(value).toLocaleString("zh-CN") : "—";

const financeViews = {
  "finance-settlement-130": {
    alertDescription: "这里只能计算订单在 Ozon 平台侧的销售应计、佣金和净贡献；采购、物流、税费与汇率成本尚未接入。",
    alertTitle: "订单平台贡献不等于最终利润",
    description: "按订单号归集平台可观测收入与费用；完整成本接入前不冒充最终利润。",
    emptyDescription: "近 30 天暂无可关联订单号的财务流水",
    title: "订单利润",
  },
  "finance-settlement-131": {
    alertDescription: "当前展示 Seller API 返回的财务流水与平台净结算，只读同步不会发起提现、调账或其他资金操作。",
    alertTitle: "只读结算观测",
    description: "查看 Ozon 财务流水、销售应计、佣金与平台净结算结果。",
    emptyDescription: "近 30 天暂无平台结算流水",
    title: "平台结算与回款",
  },
  "finance-settlement-132": {
    alertDescription: "当前费用中心只纳入流水中可识别的佣金或负向金额；采购、头程、仓储合同账单与税费归集仍待接入。",
    alertTitle: "平台净结果不等于最终利润",
    description: "查看平台流水中已经观测到的佣金和负向费用项目；不虚构尚未接入的成本。",
    emptyDescription: "近 30 天暂无可识别的平台费用流水",
    title: "费用中心",
  },
} as const;

const orderColumns: TableProps<FinanceTransaction>["columns"] = [
  { title: "订单号", dataIndex: "external_posting_number", render: (value: string | null) => value ?? "—" },
  { title: "发生时间", dataIndex: "operation_at", render: operationTime },
  { title: "订单业务", dataIndex: "operation_name", render: (value: string | null, row) => value ?? row.operation_type },
  { title: "销售应计", dataIndex: "accruals_for_sale", render: money },
  { title: "平台费用", dataIndex: "sale_commission", render: money },
  { title: "平台贡献", dataIndex: "amount", render: money },
];

const settlementColumns: TableProps<FinanceTransaction>["columns"] = [
  { title: "平台流水号", dataIndex: "external_operation_id" },
  { title: "发生时间", dataIndex: "operation_at", render: operationTime },
  { title: "业务类型", dataIndex: "operation_type" },
  { title: "交易类型", dataIndex: "transaction_type", render: (value: string | null) => value ?? "—" },
  { title: "销售应计", dataIndex: "accruals_for_sale", render: money },
  { title: "平台净额", dataIndex: "amount", render: money },
];

const feeColumns: TableProps<FinanceTransaction>["columns"] = [
  { title: "费用类型", dataIndex: "operation_name", render: (value: string | null, row) => value ?? row.operation_type },
  { title: "关联订单", dataIndex: "external_posting_number", render: (value: string | null) => value ?? "—" },
  { title: "发生时间", dataIndex: "operation_at", render: operationTime },
  { title: "佣金费用", dataIndex: "sale_commission", render: money },
  { title: "流水净额", dataIndex: "amount", render: money },
  { title: "观测时间", dataIndex: "observed_at", render: (value: string) => new Date(value).toLocaleString("zh-CN") },
];

export function FinanceObservationPage() {
  const [searchParams] = useSearchParams();
  const viewId = sharedRouteViewId(
    "finance",
    searchParams,
  ) as keyof typeof financeViews;
  const view = financeViews[viewId];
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
  const orderTransactions = data.transactions.filter((row) => Boolean(row.external_posting_number));
  const feeTransactions = data.transactions.filter(
    (row) => Number(row.sale_commission) !== 0 || Number(row.amount) < 0,
  );
  const transactions = viewId === "finance-settlement-130"
    ? orderTransactions
    : viewId === "finance-settlement-132"
      ? feeTransactions
      : data.transactions;
  const columns = viewId === "finance-settlement-130"
    ? orderColumns
    : viewId === "finance-settlement-132"
      ? feeColumns
      : settlementColumns;

  return (
    <main style={{ padding: 24, width: "100%" }}>
      {contextHolder}
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <Flex justify="space-between" align="flex-start" gap={16} wrap>
          <div>
            <Typography.Title level={2} style={{ marginBottom: 4 }}>{view.title}</Typography.Title>
            <Typography.Text type="secondary">{view.description}</Typography.Text>
          </div>
          <Button type="primary" icon={<RefreshCw size={16} />} loading={sync.isPending} onClick={() => sync.mutate()}>
            同步近 30 天
          </Button>
        </Flex>
        <Alert
          type={viewId === "finance-settlement-131" ? "info" : "warning"}
          showIcon
          title={view.alertTitle}
          description={view.alertDescription}
        />
        {viewId === "finance-settlement-130" && (
          <Row gutter={[16, 16]}>
            <Col xs={12} lg={6}><Card><Statistic title="订单关联流水" value={orderTransactions.length} /></Card></Col>
            <Col xs={12} lg={6}><Card><Statistic title="订单销售应计" value={sum(orderTransactions, "accruals_for_sale")} precision={2} suffix="RUB" /></Card></Col>
            <Col xs={12} lg={6}><Card><Statistic title="订单平台费用" value={sum(orderTransactions, "sale_commission")} precision={2} suffix="RUB" /></Card></Col>
            <Col xs={12} lg={6}><Card><Statistic title="订单平台贡献" value={sum(orderTransactions, "amount")} precision={2} suffix="RUB" /></Card></Col>
          </Row>
        )}
        {viewId === "finance-settlement-131" && (
          <Row gutter={[16, 16]}>
            <Col xs={12} lg={6}><Card><Statistic title="销售应计" value={Number(data.gross_sales)} precision={2} suffix="RUB" /></Card></Col>
            <Col xs={12} lg={6}><Card><Statistic title="平台佣金" value={Number(data.commission_total)} precision={2} suffix="RUB" /></Card></Col>
            <Col xs={12} lg={6}><Card><Statistic title="平台净结算" value={Number(data.platform_net_result)} precision={2} suffix="RUB" /></Card></Col>
            <Col xs={12} lg={6}><Card><Statistic title="平台流水笔数" value={data.transaction_count} /></Card></Col>
          </Row>
        )}
        {viewId === "finance-settlement-132" && (
          <Row gutter={[16, 16]}>
            <Col xs={12} lg={6}><Card><Statistic title="费用流水笔数" value={feeTransactions.length} /></Card></Col>
            <Col xs={12} lg={6}><Card><Statistic title="佣金费用" value={sum(feeTransactions, "sale_commission")} precision={2} suffix="RUB" /></Card></Col>
            <Col xs={12} lg={6}><Card><Statistic title="费用流水净额" value={sum(feeTransactions, "amount")} precision={2} suffix="RUB" /></Card></Col>
            <Col xs={12} lg={6}><Card><Statistic title="最近观测" value={data.latest_observed_at ? new Date(data.latest_observed_at).toLocaleDateString("zh-CN") : "—"} /></Card></Col>
          </Row>
        )}
        <Card styles={{ body: { padding: 0 } }}>
          <Table<FinanceTransaction>
            rowKey="external_operation_id"
            loading={summary.isLoading}
            dataSource={transactions}
            locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={view.emptyDescription} /> }}
            scroll={{ x: viewId === "finance-settlement-131" ? 1040 : 920 }}
            columns={columns}
          />
        </Card>
      </Space>
    </main>
  );
}
