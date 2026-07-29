import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import { useState } from "react";

import { createPublicationDryRun, listPublicationDryRuns } from "./api";

type FormValue = {
  productId: string;
  contentPackageId: string;
  imagePackageIds: string;
  storeReference: string;
  categoryId: string;
  offerId: string;
  price: number;
};

export function PublicationDryRunPage() {
  const [productId, setProductId] = useState("");
  const dryRuns = useQuery({
    enabled: Boolean(productId),
    queryKey: ["publication-dry-runs", productId],
    queryFn: ({ signal }) => listPublicationDryRuns(productId, signal),
  });
  const create = useMutation({
    mutationFn: (value: FormValue) =>
      createPublicationDryRun(value.productId, value),
    onSuccess: (_, value) => setProductId(value.productId),
  });
  return (
    <main style={{ padding: 24, width: "100%" }}>
      <Space direction="vertical" size={20} style={{ width: "100%" }}>
        <Typography.Title level={2}>Ozon 刊登校验与 Dry-run</Typography.Title>
        <Alert
          showIcon
          type="warning"
          message="仅生成刊登映射和校验快照，不连接店铺、不写入 Ozon"
          description="真实 Client-Id、Api-Key、店铺映射和生产写入开关将在对外开放前单独复测与授权。"
        />
        <Card title="创建刊登预检">
          <Form<FormValue>
            layout="vertical"
            onFinish={(value) => create.mutate(value)}
          >
            <Form.Item name="productId" label="商品 ID" rules={[{ required: true }]}>
              <Input />
            </Form.Item>
            <Form.Item name="contentPackageId" label="冻结内容包 ID" rules={[{ required: true }]}>
              <Input />
            </Form.Item>
            <Form.Item name="imagePackageIds" label="冻结图片包 ID（逗号或换行分隔）" rules={[{ required: true }]}>
              <Input.TextArea rows={2} />
            </Form.Item>
            <Form.Item name="storeReference" label="目标店铺内部引用" rules={[{ required: true }]}>
              <Input />
            </Form.Item>
            <Form.Item name="categoryId" label="Ozon 类目 ID" rules={[{ required: true }]}>
              <Input />
            </Form.Item>
            <Form.Item name="offerId" label="商家 SKU / Offer ID" rules={[{ required: true }]}>
              <Input />
            </Form.Item>
            <Form.Item name="price" label="售价（RUB）" rules={[{ required: true }]}>
              <InputNumber min={0.01} precision={2} />
            </Form.Item>
            <Button type="primary" htmlType="submit" loading={create.isPending}>
              生成 Dry-run
            </Button>
          </Form>
        </Card>
        <Card title="预检历史">
          <Table
            rowKey="id"
            dataSource={dryRuns.data ?? []}
            columns={[
              { title: "平台", dataIndex: "platform" },
              { title: "目标店铺", dataIndex: "store_reference" },
              {
                title: "状态",
                dataIndex: "status",
                render: (value) => <Tag color={value === "READY" ? "green" : "red"}>{value}</Tag>,
              },
              { title: "写入平台", render: () => <Tag>否</Tag> },
              { title: "快照摘要", dataIndex: "digest", ellipsis: true },
            ]}
          />
        </Card>
      </Space>
    </main>
  );
}
