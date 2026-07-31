import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Card, Descriptions, Empty, Form, Input, List, Space, Tag, Typography } from "antd";
import { useEffect, useState } from "react";

import { CapabilityImplementationNotice } from "@/app-shell/CapabilityImplementationNotice";
import { ApiError } from "@/shared/api/errors";
import { generateContentDraft, listContentDrafts } from "./api";

const { Paragraph, Text, Title } = Typography;

export function ContentStudioPage() {
  const client = useQueryClient();
  const [productId, setProductId] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [form] = Form.useForm<{ productId: string; factPackageId: string }>();
  useEffect(() => {
    const initialProductId = new URLSearchParams(window.location.search).get("productId") ?? "";
    if (initialProductId) {
      setProductId(initialProductId);
      form.setFieldValue("productId", initialProductId);
    }
  }, [form]);
  const queryKey = ["content-drafts", productId] as const;
  const drafts = useQuery({
    enabled: Boolean(productId),
    queryKey,
    queryFn: ({ signal }) => listContentDrafts(productId, signal),
  });
  const generate = useMutation({
    mutationFn: (value: { productId: string; factPackageId: string }) =>
      generateContentDraft(value.productId, value.factPackageId),
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: async (_, value) => {
      setProductId(value.productId);
      setFeedback("俄语内容草稿已从冻结事实包生成");
      await client.invalidateQueries({ queryKey: ["content-drafts", value.productId] });
    },
  });

  return (
    <main style={{ padding: 24, width: "100%" }}>
      <Space direction="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Text type="secondary">商品与内容 / AI 内容中心</Text>
          <Title level={2} style={{ margin: "6px 0" }}>俄语内容工作台</Title>
          <Paragraph type="secondary">基于已确认并冻结的商品事实生成可追溯草稿，不从模型猜测缺失事实。</Paragraph>
        </div>
        <CapabilityImplementationNotice capabilityId="content-ai-042" />
        <Alert
          showIcon
          type="warning"
          message="当前为零费用模板预览模式"
          description="页面不会调用外部付费模型，也不会产生 Token 费用。真实 AI Provider、配额与计费需在后续获得一次明确确认后启用。"
        />
        {feedback ? <Alert closable showIcon message={feedback} onClose={() => setFeedback(null)} /> : null}
        <Card title="从冻结事实包生成草稿">
          <Form form={form} layout="vertical" onFinish={(value) => generate.mutate(value)}>
            <Form.Item name="productId" label="商品 ID" rules={[{ required: true }]}><Input /></Form.Item>
            <Form.Item name="factPackageId" label="冻结事实包 ID" rules={[{ required: true }]}><Input /></Form.Item>
            <Button type="primary" htmlType="submit" loading={generate.isPending}>生成俄语草稿</Button>
          </Form>
        </Card>
        <Card title="内容版本">
          {!productId ? <Empty description="输入商品与事实包后生成或查看内容版本" /> : (
            <List
              loading={drafts.isLoading}
              dataSource={drafts.data ?? []}
              locale={{ emptyText: "该商品还没有内容草稿" }}
              renderItem={(draft) => (
                <List.Item>
                  <Card style={{ width: "100%" }}>
                    <Space direction="vertical" size={12} style={{ width: "100%" }}>
                      <Space wrap>
                        <Tag color={draft.status === "BLOCKED" ? "error" : "processing"}>{draft.status === "DRAFT" ? "草稿" : "缺少事实"}</Tag>
                        <Tag>版本 {draft.version}</Tag>
                        <Tag>{draft.provider_mode}</Tag>
                        <Text type="secondary">事实包 v{draft.fact_package_version}</Text>
                      </Space>
                      <Title level={4}>{draft.title || "缺少商品名称，无法生成"}</Title>
                      {draft.blockers.length ? <Alert type="error" showIcon message={`阻塞：${draft.blockers.join(", ")}`} /> : null}
                      <List size="small" dataSource={draft.bullets} renderItem={(item) => <List.Item>{item}</List.Item>} />
                      <Paragraph>{draft.description}</Paragraph>
                      <Descriptions
                        size="small"
                        column={2}
                        items={Object.entries(draft.specifications).map(([key, value]) => ({ key, label: key, children: value }))}
                      />
                    </Space>
                  </Card>
                </List.Item>
              )}
            />
          )}
        </Card>
      </Space>
    </main>
  );
}

const safeError = (error: unknown) => error instanceof ApiError ? error.message : "内容生成服务暂时不可用";

