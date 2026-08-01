import { Flex, Progress, Space, Typography } from "antd";

type Props = {
  calculation: Record<string, unknown>;
  currency: string;
};

const valueOf = (value: unknown) => Number(value ?? 0);

export function CostWaterfall({ calculation, currency }: Props) {
  const revenue = valueOf(calculation.evaluated_sale_price);
  const rows = [
    { label: "采购成本", value: valueOf(calculation.purchase_cost_target), color: "#e06935" },
    { label: "跨境物流", value: valueOf(calculation.logistics_cost), color: "#d99a2b" },
    { label: "平台费用", value: valueOf(calculation.platform_fee), color: "#6b7f95" },
  ];
  const knownCosts = rows.reduce((sum, item) => sum + item.value, 0);
  const fixed = valueOf(calculation.total_fixed_cost_target);
  if (fixed > knownCosts) {
    rows.push({ label: "其他成本", value: fixed - knownCosts, color: "#9a86a4" });
  }
  const profit = valueOf(calculation.profit);
  const denominator = Math.max(revenue, 1);
  return (
    <Space orientation="vertical" size={12} style={{ width: "100%" }} aria-label="成本瀑布">
      <Flex justify="space-between"><Typography.Text strong>销售收入</Typography.Text><Typography.Text strong>{revenue.toFixed(2)} {currency}</Typography.Text></Flex>
      {rows.map((row) => (
        <div key={row.label}>
          <Flex justify="space-between"><Typography.Text>{row.label}</Typography.Text><Typography.Text>{row.value.toFixed(2)} {currency}</Typography.Text></Flex>
          <Progress percent={Math.min(100, Math.round((row.value / denominator) * 100))} showInfo={false} strokeColor={row.color} />
        </div>
      ))}
      <Flex justify="space-between"><Typography.Text strong>预计利润</Typography.Text><Typography.Text strong type={profit < 0 ? "danger" : "success"}>{profit.toFixed(2)} {currency}</Typography.Text></Flex>
    </Space>
  );
}
