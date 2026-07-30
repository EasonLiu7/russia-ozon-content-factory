import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Flex,
  Row,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from "antd";
import { RefreshCw } from "lucide-react";

import {
  getCommerceObservation,
  requestOzonCommerceSync,
  type CommerceInventory,
  type CommercePrice,
  type CommercePromotion,
  type CommerceWarehouse,
} from "./api";

const queryKey = ["operations", "commerce-observation"] as const;
const empty = (
  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="测试店铺暂无数据" />
);
const time = (value: string) =>
  new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));

export function CommerceObservationPage() {
  const queryClient = useQueryClient();
  const [messageApi, contextHolder] = message.useMessage();
  const observation = useQuery({
    queryKey,
    queryFn: ({ signal }) => getCommerceObservation(signal),
  });
  const sync = useMutation({
    mutationFn: requestOzonCommerceSync,
    onSuccess: async () => {
      await messageApi.success("只读同步任务已进入队列");
      await queryClient.invalidateQueries({ queryKey });
    },
    onError: () => void messageApi.error("同步任务创建失败，请稍后重试"),
  });
  const data = observation.data ?? {
    prices: [],
    inventory: [],
    warehouses: [],
    promotions: [],
  };
  const availableStock = data.inventory.reduce(
    (sum, item) => sum + item.present_quantity,
    0,
  );
  const reservedStock = data.inventory.reduce(
    (sum, item) => sum + item.reserved_quantity,
    0,
  );

  return (
    <main style={{ padding: 24, width: "100%" }}>
      {contextHolder}
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <Flex justify="space-between" align="flex-start" gap={16} wrap>
          <div>
            <Typography.Title level={2} style={{ marginBottom: 4 }}>
              价格、库存与促销观测
            </Typography.Title>
            <Typography.Text type="secondary">
              查看 Ozon 当前价格、库存、仓库和促销快照。
            </Typography.Text>
          </div>
          <Button
            type="primary"
            icon={<RefreshCw size={16} />}
            loading={sync.isPending}
            onClick={() => sync.mutate()}
          >
            同步只读快照
          </Button>
        </Flex>
        <Alert
          type="info"
          showIcon
          title="当前只观测，不改价、不改库存、不报名促销"
          description="所有数据来自 Seller API 只读接口；外部写入能力保持关闭。"
        />
        <Row gutter={[16, 16]}>
          <Col xs={12} lg={6}>
            <Card><Statistic title="价格记录" value={data.prices.length} /></Card>
          </Col>
          <Col xs={12} lg={6}>
            <Card><Statistic title="可售库存" value={availableStock} /></Card>
          </Col>
          <Col xs={12} lg={6}>
            <Card><Statistic title="预留库存" value={reservedStock} /></Card>
          </Col>
          <Col xs={12} lg={6}>
            <Card><Statistic title="促销活动" value={data.promotions.length} /></Card>
          </Col>
        </Row>
        <Card>
          <Tabs
            items={[
              {
                key: "prices",
                label: `价格 (${data.prices.length})`,
                children: (
                  <Table<CommercePrice>
                    rowKey="external_product_id"
                    loading={observation.isLoading}
                    dataSource={data.prices}
                    pagination={{ pageSize: 20 }}
                    locale={{ emptyText: empty }}
                    scroll={{ x: 900 }}
                    columns={[
                      { title: "商品 ID", dataIndex: "external_product_id" },
                      { title: "Offer ID", dataIndex: "external_offer_id", render: (value: string | null) => value ?? "—" },
                      { title: "当前价", dataIndex: "retail_price", render: (value: string | null, row) => value ? `${value} ${row.currency_code ?? ""}` : "—" },
                      { title: "营销价", dataIndex: "marketing_price", render: (value: string | null) => value ?? "—" },
                      { title: "最低价", dataIndex: "min_price", render: (value: string | null) => value ?? "—" },
                      { title: "观测时间", dataIndex: "observed_at", render: time },
                    ]}
                  />
                ),
              },
              {
                key: "inventory",
                label: `库存 (${data.inventory.length})`,
                children: (
                  <Table<CommerceInventory>
                    rowKey={(row) => `${row.external_product_id}:${row.external_sku_id}:${row.stock_type}`}
                    dataSource={data.inventory}
                    locale={{ emptyText: empty }}
                    columns={[
                      { title: "商品 ID", dataIndex: "external_product_id" },
                      { title: "SKU", dataIndex: "external_sku_id" },
                      { title: "类型", dataIndex: "stock_type" },
                      { title: "可售", dataIndex: "present_quantity" },
                      { title: "预留", dataIndex: "reserved_quantity" },
                      { title: "观测时间", dataIndex: "observed_at", render: time },
                    ]}
                  />
                ),
              },
              {
                key: "warehouses",
                label: `仓库 (${data.warehouses.length})`,
                children: (
                  <Table<CommerceWarehouse>
                    rowKey="external_warehouse_id"
                    dataSource={data.warehouses}
                    locale={{ emptyText: empty }}
                    columns={[
                      { title: "仓库", dataIndex: "display_name" },
                      { title: "仓库 ID", dataIndex: "external_warehouse_id" },
                      { title: "履约类型", dataIndex: "warehouse_type" },
                      { title: "状态", dataIndex: "status", render: (value: string) => <Tag>{value}</Tag> },
                      { title: "观测时间", dataIndex: "observed_at", render: time },
                    ]}
                  />
                ),
              },
              {
                key: "promotions",
                label: `促销 (${data.promotions.length})`,
                children: (
                  <Table<CommercePromotion>
                    rowKey="external_action_id"
                    dataSource={data.promotions}
                    locale={{ emptyText: empty }}
                    columns={[
                      { title: "活动", dataIndex: "title" },
                      { title: "活动 ID", dataIndex: "external_action_id" },
                      { title: "已参与商品", dataIndex: "participating_products_count" },
                      { title: "可参与商品", dataIndex: "potential_products_count" },
                      { title: "观测时间", dataIndex: "observed_at", render: time },
                    ]}
                  />
                ),
              },
            ]}
          />
        </Card>
      </Space>
    </main>
  );
}
