import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Card, Descriptions, Empty, Form, List, Select, Space, Tag, Typography } from "antd";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";

import { CapabilityImplementationNotice } from "@/app-shell/CapabilityImplementationNotice";
import { listProductFactPackages } from "@/features/evidence/api";
import { listMasterProducts } from "@/features/merchandising/api";
import { WorkflowNavigator } from "@/features/merchandising/WorkflowNavigator";
import { ApiError } from "@/shared/api/errors";
import { generateContentDraft, listContentDrafts } from "./api";

const { Paragraph, Text, Title } = Typography;

export function ContentStudioPage() {
  const client = useQueryClient();
  const [masterProductId, setMasterProductId] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [form] = Form.useForm<{ masterProductId: string; factPackageId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const products = useQuery({
    queryKey: ["merchandising", "master-products"],
    queryFn: ({ signal }) => listMasterProducts(signal),
  });
  const selectedProduct = products.data?.items.find((item) => item.id === masterProductId);
  const productId = selectedProduct?.catalog_product_id ?? "";
  const factPackages = useQuery({
    enabled: Boolean(productId),
    queryKey: ["fact-packages", productId],
    queryFn: ({ signal }) => listProductFactPackages(productId, signal),
  });
  useEffect(() => {
    const requested = searchParams.get("productId") ?? "";
    const initial = products.data?.items.find((item) => item.id === requested)?.id
      ?? products.data?.items[0]?.id
      ?? "";
    if (initial && initial !== masterProductId) {
      setMasterProductId(initial);
      form.setFieldValue("masterProductId", initial);
    }
  }, [form, masterProductId, products.data?.items, searchParams]);
  useEffect(() => {
    const latest = factPackages.data?.[0]?.id;
    if (latest) form.setFieldValue("factPackageId", latest);
  }, [factPackages.data, form]);
  const queryKey = ["content-drafts", productId] as const;
  const drafts = useQuery({
    enabled: Boolean(productId),
    queryKey,
    queryFn: ({ signal }) => listContentDrafts(productId, signal),
  });
  const generate = useMutation({
    mutationFn: (value: { masterProductId: string; factPackageId: string }) => {
      const sourceProductId = products.data?.items.find((item) => item.id === value.masterProductId)?.catalog_product_id;
      if (!sourceProductId) throw new Error("该标准商品尚未关联可追溯货源商品");
      return generateContentDraft(sourceProductId, value.factPackageId);
    },
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: async (_, value) => {
      setFeedback("俄语内容草稿已从冻结事实包生成");
      await client.invalidateQueries({ queryKey: ["content-drafts", productId] });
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
        <WorkflowNavigator current="CONTENT" />
        <Alert showIcon type="info" message="事实优先，AI 不补猜" description="草稿只引用已确认并冻结的事实；外部模型失败不会覆盖已有内容版本，可在任务恢复后重试。" />
        {feedback ? <Alert closable showIcon message={feedback} onClose={() => setFeedback(null)} /> : null}
        <Card title="从冻结事实包生成草稿">
          <Form form={form} layout="vertical" onFinish={(value) => generate.mutate(value)}>
            <Form.Item name="masterProductId" label="标准商品" rules={[{ required: true }]}>
              <Select
                loading={products.isLoading}
                onChange={(value) => { setMasterProductId(value); form.setFieldValue("factPackageId", undefined); const next = new URLSearchParams(searchParams); next.set("productId", value); setSearchParams(next, { replace: true }); }}
                options={(products.data?.items ?? []).map((item) => ({ value: item.id, label: `${item.product_code} / ${item.name}` }))}
              />
            </Form.Item>
            {!selectedProduct?.catalog_product_id ? <Alert style={{ marginBottom: 16 }} type="warning" showIcon message="该商品没有可追溯货源事实对象" description="自有供应链商品需先在商品事实入口建立并确认事实；系统不会把标准商品 ID 冒充原始货源 ID。" /> : null}
            <Form.Item name="factPackageId" label="冻结事实包" rules={[{ required: true }]}>
              <Select
                loading={factPackages.isLoading}
                options={(factPackages.data ?? []).map((item) => ({ value: item.id, label: `版本 ${item.version} · ${item.fact_count} 条事实 · ${item.digest.slice(0, 10)}` }))}
                placeholder={productId ? "选择已冻结事实版本" : "请先选择具备货源事实的标准商品"}
              />
            </Form.Item>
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

