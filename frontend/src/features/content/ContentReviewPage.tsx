import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Empty,
  Form,
  Input,
  List,
  Modal,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import { useState } from "react";

import { CapabilityImplementationNotice } from "@/app-shell/CapabilityImplementationNotice";
import { ApiError } from "@/shared/api/errors";
import {
  freezeContentDraft,
  getContentQuality,
  getExportPreview,
  listContentDrafts,
  listContentPackages,
  reviewContentDraft,
  type ContentDraft,
  type ExportPreview,
} from "./api";

const { Paragraph, Text, Title } = Typography;

export function ContentReviewPage() {
  const client = useQueryClient();
  const [productId, setProductId] = useState("");
  const [selected, setSelected] = useState<ContentDraft | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [preview, setPreview] = useState<ExportPreview | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const drafts = useQuery({
    enabled: Boolean(productId),
    queryKey: ["content-drafts", productId],
    queryFn: ({ signal }) => listContentDrafts(productId, signal),
  });
  const packages = useQuery({
    enabled: Boolean(productId),
    queryKey: ["content-packages", productId],
    queryFn: ({ signal }) => listContentPackages(productId, signal),
  });
  const quality = useQuery({
    enabled: Boolean(selected),
    queryKey: ["content-quality", selected?.id],
    queryFn: ({ signal }) => getContentQuality(selected!.id, signal),
  });
  const review = useMutation({
    mutationFn: (value: { draft: ContentDraft; decision: "APPROVE" | "REJECT"; reason: string }) =>
      reviewContentDraft(value.draft.id, value.decision, value.reason, value.draft.row_version),
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: async (value) => {
      setSelected(value);
      setRejectReason("");
      setFeedback(value.status === "APPROVED" ? "内容已批准，可以冻结内容包。" : "内容已驳回并保留审核记录。");
      await client.invalidateQueries({ queryKey: ["content-drafts", productId] });
    },
  });
  const freeze = useMutation({
    mutationFn: (draftId: string) => freezeContentDraft(draftId),
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: async () => {
      setFeedback("已冻结不可变内容包；后续刊登只能引用冻结版本。");
      await client.invalidateQueries({ queryKey: ["content-packages", productId] });
    },
  });
  const loadPreview = useMutation({
    mutationFn: (packageId: string) => getExportPreview(packageId),
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: setPreview,
  });

  return (
    <main style={{ padding: 24, width: "100%" }}>
      <Space direction="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Text type="secondary">商品与内容 / 内容合规</Text>
          <Title level={2} style={{ margin: "6px 0" }}>内容审核与冻结</Title>
          <Paragraph type="secondary">
            质量门禁先检查事实阻塞、必填内容和高风险声明，再由运营人员明确批准或驳回。
          </Paragraph>
        </div>
        <CapabilityImplementationNotice capabilityId="content-ai-048" />
        <Alert
          showIcon
          type="info"
          message="导出仅为内部预览"
          description="本页不会连接或写入 Ozon。所有冻结包都带摘要，可在未来平台刊登阶段校验内容是否被修改。"
        />
        {feedback ? <Alert closable showIcon message={feedback} onClose={() => setFeedback(null)} /> : null}
        <Card>
          <Form
            layout="inline"
            onFinish={(value: { productId: string }) => {
              setSelected(null);
              setProductId(value.productId.trim());
            }}
          >
            <Form.Item name="productId" label="商品 ID" rules={[{ required: true }]}>
              <Input style={{ width: 360 }} />
            </Form.Item>
            <Button type="primary" htmlType="submit">加载内容版本</Button>
          </Form>
        </Card>
        <Card title="待审核内容版本">
          {!productId ? <Empty description="输入商品 ID 后查看内容版本" /> : (
            <Table
              rowKey="id"
              loading={drafts.isLoading}
              dataSource={drafts.data ?? []}
              pagination={false}
              columns={[
                { title: "版本", dataIndex: "version", width: 90 },
                { title: "俄语标题", dataIndex: "title", ellipsis: true },
                {
                  title: "状态",
                  dataIndex: "status",
                  width: 120,
                  render: (status: string) => <Tag color={statusColor(status)}>{statusLabel(status)}</Tag>,
                },
                {
                  title: "操作",
                  width: 120,
                  render: (_, draft: ContentDraft) => (
                    <Button onClick={() => setSelected(draft)}>审核</Button>
                  ),
                },
              ]}
            />
          )}
        </Card>
        <Card title="已冻结内容包">
          <List
            loading={packages.isLoading}
            dataSource={packages.data ?? []}
            locale={{ emptyText: "当前商品还没有冻结内容包" }}
            renderItem={(item) => (
              <List.Item
                actions={[
                  <Button key="preview" onClick={() => loadPreview.mutate(item.id)}>
                    查看导出预览
                  </Button>,
                ]}
              >
                <List.Item.Meta
                  title={`草稿版本 ${item.content_draft_version}`}
                  description={`摘要 ${item.digest}`}
                />
              </List.Item>
            )}
          />
        </Card>
      </Space>
      <Modal
        open={Boolean(selected)}
        width={760}
        title={selected ? `审核内容版本 ${selected.version}` : "审核内容"}
        onCancel={() => setSelected(null)}
        footer={null}
        destroyOnHidden
      >
        {selected ? (
          <Space direction="vertical" size={16} style={{ width: "100%" }}>
            <Descriptions
              column={1}
              items={[
                { key: "title", label: "标题", children: selected.title || "—" },
                { key: "description", label: "描述", children: selected.description || "—" },
              ]}
            />
            <Alert
              showIcon
              type={quality.data?.passed ? "success" : "warning"}
              message={quality.data?.passed ? "质量门禁通过" : "质量门禁未通过"}
              description={
                quality.data?.findings.length
                  ? quality.data.findings.map((item) => item.message).join("；")
                  : "必填字段、事实阻塞与基础禁限词检查均通过。"
              }
            />
            <Input.TextArea
              rows={3}
              value={rejectReason}
              placeholder="驳回时必须填写原因"
              onChange={(event) => setRejectReason(event.target.value)}
            />
            <Space>
              <Button
                type="primary"
                disabled={!quality.data?.passed || selected.status !== "DRAFT"}
                loading={review.isPending}
                onClick={() => review.mutate({ draft: selected, decision: "APPROVE", reason: "人工审核通过" })}
              >
                批准
              </Button>
              <Button
                danger
                disabled={!rejectReason.trim() || !["DRAFT", "BLOCKED"].includes(selected.status)}
                loading={review.isPending}
                onClick={() => review.mutate({ draft: selected, decision: "REJECT", reason: rejectReason })}
              >
                驳回
              </Button>
              <Button
                disabled={selected.status !== "APPROVED"}
                loading={freeze.isPending}
                onClick={() => freeze.mutate(selected.id)}
              >
                冻结内容包
              </Button>
            </Space>
          </Space>
        ) : null}
      </Modal>
      <Modal
        open={Boolean(preview)}
        width={760}
        title="平台导出预览（不会写入平台）"
        footer={null}
        onCancel={() => setPreview(null)}
      >
        {preview ? (
          <Space direction="vertical" style={{ width: "100%" }}>
            <Alert type="success" showIcon message="PREVIEW_ONLY · external_write=false" />
            <Paragraph copyable={{ text: JSON.stringify(preview.payload, null, 2) }}>
              <pre style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(preview.payload, null, 2)}</pre>
            </Paragraph>
          </Space>
        ) : null}
      </Modal>
    </main>
  );
}

const safeError = (error: unknown) =>
  error instanceof ApiError ? error.message : "内容审核服务暂时不可用";

const statusLabel = (status: string) =>
  ({ DRAFT: "草稿", BLOCKED: "阻塞", APPROVED: "已批准", REJECTED: "已驳回" })[status] ?? status;

const statusColor = (status: string) =>
  ({ DRAFT: "processing", BLOCKED: "error", APPROVED: "success", REJECTED: "default" })[status] ?? "default";
