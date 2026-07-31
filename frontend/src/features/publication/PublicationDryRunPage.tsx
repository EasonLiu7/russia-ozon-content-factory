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
import { useEffect, useState } from "react";

import {
  createPublicationDryRun,
  getOzonProviderStatus,
  listPublicationDryRuns,
} from "./api";

type FormValue = {
  productId: string;
  contentPackageId: string;
  imagePackageIds: string;
  storeReference: string;
  categoryId: string;
  typeId: string;
  offerId: string;
  price: number;
};

export function PublicationDryRunPage() {
  const [productId, setProductId] = useState("");
  const [form] = Form.useForm<FormValue>();
  useEffect(() => {
    const initialProductId = new URLSearchParams(window.location.search).get("productId") ?? "";
    if (initialProductId) {
      setProductId(initialProductId);
      form.setFieldValue("productId", initialProductId);
    }
  }, [form]);
  const providerStatus = useQuery({
    queryKey: ["ozon-provider-status"],
    queryFn: ({ signal }) => getOzonProviderStatus(signal),
  });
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
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <Typography.Title level={2}>Ozon 刊登校验与 Dry-run</Typography.Title>
        <Alert
          showIcon
          type={providerStatus.data?.connected ? "success" : "warning"}
          title={
            providerStatus.data?.connected
              ? "Ozon 真实只读连接已验证"
              : "Ozon 只读连接尚未验证"
          }
          description={
            providerStatus.data?.connected ? (
              <Space wrap>
                <Typography.Text strong>
                  {providerStatus.data.seller_name}
                </Typography.Text>
                <Typography.Text>
                  店铺引用：{providerStatus.data.store_reference}
                </Typography.Text>
                <Typography.Text>
                  仓库：{providerStatus.data.warehouse_count}
                </Typography.Text>
                <Tag color="blue">不会写入 Ozon</Tag>
              </Space>
            ) : (
              "当前仅生成本地刊登映射和校验快照；连接启用后会读取店铺、仓库和类目，但生产写入仍保持关闭。"
            )
          }
        />
        <Card title="创建刊登预检">
          <Form<FormValue>
            form={form}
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
            <Form.Item
              name="storeReference"
              label="目标店铺内部引用"
              rules={[{ required: true }]}
              extra={
                providerStatus.data?.connected
                  ? `当前测试店铺：${providerStatus.data.store_reference}`
                  : undefined
              }
            >
              <Input />
            </Form.Item>
            <Form.Item
              name="categoryId"
              label="Ozon 描述类目 ID"
              rules={[{ required: true }]}
              extra="Dry-run 会通过 Seller API 只读核验类目并解析商品类型 ID。"
            >
              <Input />
            </Form.Item>
            <Form.Item
              name="typeId"
              label="Ozon 商品类型 ID"
              rules={[{ required: true }]}
              extra="必须是所选描述类目下的真实商品类型；Dry-run 会通过 Seller API 只读核验归属关系。"
            >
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
