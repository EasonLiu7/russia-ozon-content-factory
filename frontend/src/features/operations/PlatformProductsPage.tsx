import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Avatar,
  Button,
  Card,
  Col,
  Empty,
  Flex,
  Image,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import { RefreshCw } from "lucide-react";

import {
  listPlatformProducts,
  requestOzonCatalogSync,
  type PlatformProduct,
} from "./api";

const queryKey = ["operations", "platform-products"] as const;

const moderationColor = (status: string | null) => {
  if (status === "approved") return "success";
  if (status === "declined" || status === "failed") return "error";
  return "processing";
};

export function PlatformProductsPage() {
  const queryClient = useQueryClient();
  const [messageApi, contextHolder] = message.useMessage();
  const products = useQuery({
    queryKey,
    queryFn: ({ signal }) => listPlatformProducts(signal),
  });
  const sync = useMutation({
    mutationFn: requestOzonCatalogSync,
    onSuccess: async () => {
      await messageApi.success("同步任务已进入队列");
      await queryClient.invalidateQueries({ queryKey });
    },
    onError: () => {
      void messageApi.error("同步任务创建失败，请稍后重试");
    },
  });
  const items = products.data?.items ?? [];
  const approved = items.filter(
    ({ moderation_status }) => moderation_status === "approved",
  ).length;
  const needsAttention = items.filter(
    ({ moderation_status }) =>
      moderation_status != null && moderation_status !== "approved",
  ).length;

  return (
    <main style={{ padding: 24, width: "100%" }}>
      {contextHolder}
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <Flex justify="space-between" align="flex-start" gap={16} wrap>
          <div>
            <Typography.Title level={2} style={{ marginBottom: 4 }}>
              平台商品
            </Typography.Title>
            <Typography.Text type="secondary">
              查看 Ozon 店铺商品、SKU、类目属性、图片与审核状态。
            </Typography.Text>
          </div>
          <Button
            type="primary"
            icon={<RefreshCw size={16} />}
            loading={sync.isPending}
            onClick={() => sync.mutate()}
          >
            同步 Ozon 商品
          </Button>
        </Flex>

        <Alert
          type="info"
          showIcon
          title="只读同步，不会写入 Ozon"
          description="当前里程碑只读取 Seller API 并保存标准化快照；刊登、改价和库存写入仍保持关闭。"
        />

        <Row gutter={[16, 16]}>
          <Col xs={24} sm={8}>
            <Card>
              <Statistic title="平台商品" value={products.data?.total ?? 0} />
            </Card>
          </Col>
          <Col xs={24} sm={8}>
            <Card>
              <Statistic title="审核通过" value={approved} />
            </Card>
          </Col>
          <Col xs={24} sm={8}>
            <Card>
              <Statistic title="需要关注" value={needsAttention} />
            </Card>
          </Col>
        </Row>

        <Card styles={{ body: { padding: 0 } }}>
          <Table<PlatformProduct>
            rowKey="id"
            loading={products.isLoading}
            dataSource={items}
            pagination={{ pageSize: 20, showSizeChanger: false }}
            locale={{
              emptyText: (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description="测试店铺暂时没有商品"
                />
              ),
            }}
            scroll={{ x: 980 }}
            columns={[
              {
                title: "商品",
                key: "product",
                width: 300,
                render: (_, product) => (
                  <Flex gap={12} align="center">
                    {product.media_urls[0] ? (
                      <Image
                        src={product.media_urls[0]}
                        width={48}
                        height={48}
                        preview={false}
                        style={{ objectFit: "cover", borderRadius: 8 }}
                      />
                    ) : (
                      <Avatar shape="square" size={48}>
                        O
                      </Avatar>
                    )}
                    <div>
                      <Typography.Text strong>{product.name}</Typography.Text>
                      <br />
                      <Typography.Text type="secondary">
                        {product.external_product_id}
                      </Typography.Text>
                    </div>
                  </Flex>
                ),
              },
              {
                title: "Offer ID",
                dataIndex: "external_offer_id",
                width: 160,
                render: (value: string | null) => value ?? "—",
              },
              {
                title: "类目 / 类型",
                key: "category",
                width: 190,
                render: (_, product) =>
                  `${product.description_category_id ?? "—"} / ${product.type_id ?? "—"}`,
              },
              {
                title: "审核状态",
                dataIndex: "moderation_status",
                width: 130,
                render: (value: string | null) => (
                  <Tag color={moderationColor(value)}>{value ?? "未知"}</Tag>
                ),
              },
              {
                title: "可见性",
                dataIndex: "visibility",
                width: 120,
                render: (value: string | null) => value ?? "—",
              },
              {
                title: "最近观测",
                dataIndex: "observed_at",
                width: 180,
                render: (value: string) =>
                  new Intl.DateTimeFormat("zh-CN", {
                    dateStyle: "medium",
                    timeStyle: "short",
                  }).format(new Date(value)),
              },
            ]}
          />
        </Card>
      </Space>
    </main>
  );
}
