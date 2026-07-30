import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Card, Empty, Flex, Space, Tag, Typography, message } from "antd";

import {
  decideAutomationSuggestion,
  listAutomationSuggestions,
  type AutomationSuggestion,
} from "./api";

const queryKey = ["operations", "automation-suggestions"] as const;

export function AutomationSuggestionsPage() {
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
  const items = suggestions.data?.items ?? [];
  return (
    <main style={{ padding: 24, width: "100%" }}>
      {contextHolder}
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Typography.Title level={2} style={{ marginBottom: 4 }}>自动化建议与人工门禁</Typography.Title>
          <Typography.Text type="secondary">根据真实运营异常生成可解释建议，先由人确认，再逐步建设安全执行器。</Typography.Text>
        </div>
        <Alert
          type="warning"
          showIcon
          title="执行器保持关闭"
          description="批准只代表记录运营意图。当前 external_write=false、execution_enabled=false，不会改价、改库存、刊登、下架或执行任何 Ozon 写入。"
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
              {item.status === "PROPOSED" && (
                <Space>
                  <Button loading={decision.isPending} onClick={() => decision.mutate({ id: item.id, value: "REJECT" })}>拒绝</Button>
                  <Button type="primary" loading={decision.isPending} onClick={() => decision.mutate({ id: item.id, value: "APPROVE" })}>批准建议</Button>
                </Space>
              )}
            </Flex>
          </Card>
        )) : <Empty description="当前没有需要人工确认的自动化建议" />}
      </Space>
    </main>
  );
}
