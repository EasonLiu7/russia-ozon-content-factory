import { useMutation } from "@tanstack/react-query";
import { Alert, Button, Card, Flex, Space, Tag, Typography } from "antd";
import { CheckSquare2, Sparkles, Tags, UserRoundCheck } from "lucide-react";

import { createProductionJob, type ProductionJobAction, type ProductionJobResult } from "./api";

type Props = {
  selectedProductIds: string[];
  onClear: () => void;
  onFinished: () => void;
};

const secondaryActions: Array<{ action: ProductionJobAction; label: string }> = [
  { action: "RECOMMEND_CATEGORY", label: "类目推荐" },
  { action: "GENERATE_CONTENT", label: "生成内容" },
  { action: "RUN_PRICING", label: "利润试算" },
  { action: "SUBMIT_REVIEW", label: "提交审核" },
  { action: "RUN_DRY_RUN", label: "批量 Dry-run" },
];

export function BatchActionBar({ selectedProductIds, onClear, onFinished }: Props) {
  const job = useMutation({
    mutationFn: ({ action, parameters = {} }: { action: ProductionJobAction; parameters?: Record<string, unknown> }) =>
      createProductionJob(action, selectedProductIds, parameters),
    onSuccess: onFinished,
  });
  if (!selectedProductIds.length) return null;
  const result = job.data as ProductionJobResult | undefined;

  return (
    <Card className="gx-batch-action-bar" size="small">
      <Flex justify="space-between" align="center" gap={12} wrap>
        <Space>
          <CheckSquare2 size={18} />
          <Typography.Text strong>已选择 {selectedProductIds.length} 件商品</Typography.Text>
          <Button type="link" onClick={onClear}>取消选择</Button>
        </Space>
        <Space wrap>
          <Button icon={<UserRoundCheck size={15} />} loading={job.isPending} onClick={() => job.mutate({ action: "ASSIGN_OWNER", parameters: { assignee_account_id: "CURRENT" } })}>
            分配给我
          </Button>
          {secondaryActions.map((item) => (
            <Button
              key={item.action}
              icon={item.action === "GENERATE_CONTENT" ? <Sparkles size={15} /> : item.action === "RECOMMEND_CATEGORY" ? <Tags size={15} /> : undefined}
              loading={job.isPending && job.variables?.action === item.action}
              onClick={() => job.mutate({ action: item.action })}
            >
              {item.label}
            </Button>
          ))}
        </Space>
      </Flex>
      {job.isError ? <Alert type="error" showIcon title="批量任务创建失败" description="请求没有落库，请稍后重试。" /> : null}
      {result ? (
        <Alert
          className="gx-batch-result"
          type={result.summary.failed ? "warning" : "success"}
          showIcon
          title={`成功 ${result.summary.succeeded}，失败 ${result.summary.failed}`}
          description={
            <Space orientation="vertical" size={4}>
              {result.items.map((item) => (
                <div key={item.product_id}>
                  <Tag color={item.status === "SUCCEEDED" ? "success" : "warning"}>{item.status}</Tag>
                  <Typography.Text>{item.message}</Typography.Text>
                </div>
              ))}
            </Space>
          }
        />
      ) : null}
    </Card>
  );
}
