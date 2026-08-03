import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Card, Empty, Flex, Space, Tag, Typography, message } from "antd";
import { useSearchParams } from "react-router";

import { sharedRouteViewId } from "@/app/sharedRouteFocus";

import {
  decideAutomationSuggestion,
  listAutomationSuggestions,
  type AutomationSuggestion,
} from "./api";

const queryKey = ["operations", "automation-suggestions"] as const;

const automationViews = {
  "automation-center-114": {
    allowDecision: false,
    alertDescription: "当前仅把已批准、非高风险的运营建议列为场景候选；执行器仍关闭，尚未形成自动运行规则。",
    alertTitle: "场景候选不会自动执行",
    description: "查看已完成人工批准、可继续配置为自动化场景的低中风险建议。",
    emptyDescription: "暂无已批准且非高风险的自动化场景候选",
    filter: (item: AutomationSuggestion) =>
      item.status === "APPROVED" && item.risk_level !== "HIGH",
    title: "自动化场景",
  },
  "automation-center-118": {
    allowDecision: true,
    alertDescription: "这里只有待决策的低中风险建议可批准或拒绝；批准只记录人工意图，不会触发平台写入。高风险建议转入人工接管队列。",
    alertTitle: "审批只记录决策",
    description: "集中审批尚未决策的低中风险建议，再逐步建设安全执行器。",
    emptyDescription: "当前没有待审批的低中风险建议",
    filter: (item: AutomationSuggestion) =>
      item.status === "PROPOSED" && item.risk_level !== "HIGH",
    title: "自动化审批门禁",
  },
  "automation-center-121": {
    allowDecision: false,
    alertDescription: "高风险、已拒绝或已过期建议只进入人工复核与接管队列；当前页面不提供批准或拒绝动作，也不会触发外部写入。",
    alertTitle: "人工接管队列保持只读",
    description: "集中处理需要人工判断、拒绝或接管的自动化异常建议。",
    emptyDescription: "当前没有高风险、已拒绝或已过期的接管事项",
    filter: (item: AutomationSuggestion) =>
      item.risk_level === "HIGH" || item.status === "REJECTED" || item.status === "EXPIRED",
    title: "异常与人工接管",
  },
} as const;

export function AutomationSuggestionsPage() {
  const [searchParams] = useSearchParams();
  const view = automationViews[
    sharedRouteViewId(
      "automation",
      searchParams,
    ) as keyof typeof automationViews
  ];
  const queryClient = useQueryClient();
  const [messageApi, contextHolder] = message.useMessage();
  const suggestions = useQuery({
    queryKey,
    queryFn: ({ signal }) => listAutomationSuggestions(signal),
  });
  const decision = useMutation({
    mutationFn: ({ id, value }: { id: string; value: "APPROVE" | "REJECT" }) =>
      decideAutomationSuggestion(id, value),
    onSuccess: async () => {
      await messageApi.success("人工决策已记录；未触发任何平台写入");
      await queryClient.invalidateQueries({ queryKey });
    },
    onError: () => void messageApi.error("决策记录失败"),
  });
  const items = (suggestions.data?.items ?? []).filter(view.filter);
  return (
    <main style={{ padding: 24, width: "100%" }}>
      {contextHolder}
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Typography.Title level={2} style={{ marginBottom: 4 }}>{view.title}</Typography.Title>
          <Typography.Text type="secondary">{view.description}</Typography.Text>
        </div>
        <Alert
          type="warning"
          showIcon
          title={view.alertTitle}
          description={`${view.alertDescription} 当前 external_write=false、execution_enabled=false。`}
        />
        {items.length ? items.map((item: AutomationSuggestion) => (
          <Card key={item.id}>
            <Flex justify="space-between" align="flex-start" gap={16} wrap>
              <Space orientation="vertical" size={6}>
                <Space>
                  <Typography.Title level={4} style={{ margin: 0 }}>{item.title}</Typography.Title>
                  <Tag color={item.status === "PROPOSED" ? "blue" : item.status === "APPROVED" ? "green" : "default"}>{item.status}</Tag>
                  <Tag>{item.risk_level}</Tag>
                </Space>
                <Typography.Text>{item.rationale}</Typography.Text>
                <Typography.Text strong>建议动作：{item.proposed_action}</Typography.Text>
              </Space>
              {view.allowDecision && item.status === "PROPOSED" && (
                <Space>
                  <Button loading={decision.isPending} onClick={() => decision.mutate({ id: item.id, value: "REJECT" })}>拒绝</Button>
                  <Button type="primary" loading={decision.isPending} onClick={() => decision.mutate({ id: item.id, value: "APPROVE" })}>批准建议</Button>
                </Space>
              )}
            </Flex>
          </Card>
        )) : <Empty description={view.emptyDescription} />}
      </Space>
    </main>
  );
}
