import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Col,
  Form,
  Input,
  InputNumber,
  Row,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";

import { CapabilityImplementationNotice } from "@/app-shell/CapabilityImplementationNotice";
import { listContentPackages } from "@/features/content/api";
import { listMasterProducts } from "@/features/merchandising/api";
import { ProductIdentity } from "@/features/merchandising/ProductIdentity";
import { WorkflowNavigator } from "@/features/merchandising/WorkflowNavigator";
import {
  createImageBatch,
  freezeImageAsset,
  getImageProviderStatus,
  listImageAssets,
  listImageJobs,
  listImagePackages,
  reviewImageAsset,
  startImageJob,
  type ImageAsset,
} from "./api";

type FormValue = {
  masterProductId: string;
  contentPackageId: string;
  imageTypes: string[];
  quantity: number;
  prompt: string;
  size: string;
  quality: string;
};

const IMAGE_TYPES = [
  { label: "白底主图", value: "MAIN" },
  { label: "详情图", value: "DETAIL" },
  { label: "场景图", value: "LIFESTYLE" },
  { label: "卖点图", value: "SELLING_POINT" },
  { label: "尺寸图", value: "SIZE" },
];

export function ImageStudioPage() {
  const queryClient = useQueryClient();
  const [masterProductId, setMasterProductId] = useState("");
  const [feedback, setFeedback] = useState("");
  const [form] = Form.useForm<FormValue>();
  const [searchParams, setSearchParams] = useSearchParams();
  const products = useQuery({
    queryKey: ["merchandising", "master-products"],
    queryFn: ({ signal }) => listMasterProducts(signal),
  });
  const selectedProduct = products.data?.items.find((item) => item.id === masterProductId);
  const productId = selectedProduct?.catalog_product_id ?? "";
  const contentPackages = useQuery({
    enabled: Boolean(productId),
    queryKey: ["content-packages", productId],
    queryFn: ({ signal }) => listContentPackages(productId, signal),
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
    const latest = contentPackages.data?.[0]?.id;
    if (latest) form.setFieldValue("contentPackageId", latest);
  }, [contentPackages.data, form]);
  const provider = useQuery({
    queryKey: ["image-provider"],
    queryFn: ({ signal }) => getImageProviderStatus(signal),
  });
  const jobs = useQuery({
    enabled: Boolean(productId),
    queryKey: ["image-jobs", productId],
    queryFn: ({ signal }) => listImageJobs(productId, signal),
  });
  const assets = useQuery({
    enabled: Boolean(productId),
    queryKey: ["image-assets", productId],
    queryFn: ({ signal }) => listImageAssets(productId, signal),
  });
  const packages = useQuery({
    enabled: Boolean(productId),
    queryKey: ["image-packages", productId],
    queryFn: ({ signal }) => listImagePackages(productId, signal),
  });
  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["image-jobs", productId] }),
      queryClient.invalidateQueries({ queryKey: ["image-assets", productId] }),
      queryClient.invalidateQueries({ queryKey: ["image-packages", productId] }),
    ]);
  };
  const create = useMutation({
    mutationFn: (value: FormValue) =>
      {
        const sourceProductId = products.data?.items.find((item) => item.id === value.masterProductId)?.catalog_product_id;
        if (!sourceProductId) throw new Error("该标准商品尚未关联可追溯货源商品");
        return createImageBatch(sourceProductId, value.contentPackageId, value);
      },
    onSuccess: async (result, value) => {
      setFeedback(
        `已创建 ${result.jobs.length} 个待执行任务，预计成本 ¥${(
          result.estimated_cost_microunits / 1_000_000
        ).toFixed(2)}；尚未调用外部模型。`,
      );
      await refresh();
    },
  });
  const start = useMutation({
    mutationFn: startImageJob,
    onSuccess: refresh,
  });
  const review = useMutation({
    mutationFn: ({
      asset,
      decision,
    }: {
      asset: ImageAsset;
      decision: "APPROVE" | "REJECT";
    }) => reviewImageAsset(asset, decision),
    onSuccess: refresh,
  });
  const freeze = useMutation({
    mutationFn: freezeImageAsset,
    onSuccess: refresh,
  });
  const quantity = Form.useWatch("quantity", form) ?? 1;
  const imageTypes = Form.useWatch("imageTypes", form) ?? ["MAIN"];
  const estimated = quantity * imageTypes.length * 0.3;

  return (
    <main style={{ padding: 24, width: "100%" }}>
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Typography.Text type="secondary">商品与内容 / 内容资产工厂</Typography.Text>
          <Typography.Title level={2} style={{ margin: "6px 0" }}>
            AI 图片工坊
          </Typography.Title>
          <Typography.Paragraph type="secondary">
            从冻结内容包创建可计价任务，完成生成、自动质检、人工审核与不可变版本冻结。
          </Typography.Paragraph>
        </div>
        <CapabilityImplementationNotice capabilityId="content-ai-044" />
        <WorkflowNavigator current="CONTENT" />
        <Alert
          showIcon
          type={provider.data?.external_calls_allowed ? "success" : "warning"}
          title={
            provider.data?.external_calls_allowed
              ? `模型 ${provider.data.model} 已启用`
              : "外部 AI 图片调用尚未启用"
          }
          description={
            provider.data?.external_calls_allowed
              ? "外部模型已启用；每次执行仍受预算校验、失败恢复和人工审核门禁控制。"
              : "当前可安全创建任务和核对成本；提供真实 API Key 与兼容接口地址后才允许执行付费调用。"
          }
        />
        {selectedProduct ? <Card size="small" title="当前生产商品"><ProductIdentity product={selectedProduct} /></Card> : null}
        {feedback ? <Alert closable title={feedback} onClose={() => setFeedback("")} /> : null}
        <Row gutter={[16, 16]}>
          <Col xl={10} xs={24}>
            <Card title="创建图片生产批次">
              <Form
                form={form}
                layout="vertical"
                initialValues={{
                  imageTypes: ["MAIN"],
                  quantity: 1,
                  size: "1024x1024",
                  quality: "medium",
                }}
                onFinish={(value) => create.mutate(value)}
              >
                <Form.Item name="masterProductId" label="标准商品" rules={[{ required: true }]}>
                  <Select
                    loading={products.isLoading}
                    onChange={(value) => { setMasterProductId(value); form.setFieldValue("contentPackageId", undefined); const next = new URLSearchParams(searchParams); next.set("productId", value); setSearchParams(next, { replace: true }); }}
                    options={(products.data?.items ?? []).map((item) => ({ value: item.id, label: `${item.product_code} / ${item.name}` }))}
                  />
                </Form.Item>
                <Form.Item name="contentPackageId" label="冻结内容包" rules={[{ required: true }]}>
                  <Select
                    loading={contentPackages.isLoading}
                    placeholder={productId ? "选择已审核冻结的俄语内容" : "该商品尚无可追溯内容对象"}
                    options={(contentPackages.data ?? []).map((item) => ({ value: item.id, label: `内容版本 ${item.content_draft_version} · ${item.digest.slice(0, 10)}` }))}
                  />
                </Form.Item>
                <Form.Item name="imageTypes" label="图片类型" rules={[{ required: true }]}>
                  <Checkbox.Group options={IMAGE_TYPES} />
                </Form.Item>
                <Form.Item name="prompt" label="生产要求" rules={[{ required: true }]}>
                  <Input.TextArea rows={4} maxLength={8000} showCount />
                </Form.Item>
                <Row gutter={12}>
                  <Col span={8}>
                    <Form.Item name="quantity" label="每类数量">
                      <InputNumber min={1} max={20} />
                    </Form.Item>
                  </Col>
                  <Col span={8}>
                    <Form.Item name="size" label="尺寸">
                      <Select options={["1024x1024", "1536x1024", "1024x1536", "2048x2048"].map((value) => ({ value }))} />
                    </Form.Item>
                  </Col>
                  <Col span={8}>
                    <Form.Item name="quality" label="质量">
                      <Select options={["low", "medium", "high"].map((value) => ({ value }))} />
                    </Form.Item>
                  </Col>
                </Row>
                <Space>
                  <Button type="primary" htmlType="submit" loading={create.isPending}>
                    创建待执行任务
                  </Button>
                  <Typography.Text strong>预计 ¥{estimated.toFixed(2)}</Typography.Text>
                </Space>
              </Form>
            </Card>
          </Col>
          <Col xl={14} xs={24}>
            <Card title="失败恢复队列">
              <Table
                rowKey="id"
                pagination={false}
                dataSource={jobs.data ?? []}
                columns={[
                  { title: "类型", dataIndex: "image_type" },
                  { title: "数量", dataIndex: "quantity" },
                  { title: "尺寸", dataIndex: "size" },
                  {
                    title: "预计成本",
                    render: (_, row) => `¥${(row.estimated_cost_microunits / 1_000_000).toFixed(2)}`,
                  },
                  { title: "状态", dataIndex: "status", render: (value) => <Tag>{value}</Tag> },
                  {
                    title: "失败原因",
                    dataIndex: "failure_code",
                    render: (value) => value || "—",
                  },
                  {
                    title: "操作",
                    render: (_, row) => (
                      <Button
                        size="small"
                        disabled={!provider.data?.external_calls_allowed || !["QUEUED", "FAILED"].includes(row.status)}
                        onClick={() => start.mutate(row.id)}
                      >
                        {row.status === "FAILED" ? "恢复执行" : "执行"}
                      </Button>
                    ),
                  },
                ]}
              />
            </Card>
          </Col>
        </Row>
        <Card title="图片版本画廊">
          <Table
            rowKey="id"
            pagination={false}
            dataSource={assets.data ?? []}
            columns={[
              { title: "版本", dataIndex: "version" },
              { title: "尺寸", render: (_, row) => `${row.width_px ?? "—"} × ${row.height_px ?? "—"}` },
              { title: "自动质检", render: (_, row) => <Tag color={row.quality_passed ? "green" : "red"}>{row.quality_passed ? "通过" : "阻断"}</Tag> },
              { title: "状态", dataIndex: "status" },
              {
                title: "操作",
                render: (_, row) => (
                  <Space>
                    <Button disabled={row.status !== "GENERATED" || !row.quality_passed} onClick={() => review.mutate({ asset: row, decision: "APPROVE" })}>批准</Button>
                    <Button disabled={row.status === "FROZEN"} onClick={() => review.mutate({ asset: row, decision: "REJECT" })}>驳回</Button>
                    <Button type="primary" disabled={row.status !== "APPROVED"} onClick={() => freeze.mutate(row.id)}>冻结版本</Button>
                  </Space>
                ),
              },
            ]}
          />
        </Card>
        <Card title={`已冻结图片包（${packages.data?.length ?? 0}）`}>
          <Typography.Paragraph type="secondary">
            冻结包只生成内部可追溯版本，不会写入 Ozon 或其他平台。
          </Typography.Paragraph>
        </Card>
      </Space>
    </main>
  );
}
