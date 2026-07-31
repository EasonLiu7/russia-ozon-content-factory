import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Flex,
  Form,
  Input,
  InputNumber,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from "antd";
import { useNavigate, useParams } from "react-router";

import {
  addProductSource,
  createListingPackage,
  createPricingQuote,
  freezeListingPackage,
  listListingPackages,
  mapOzonProduct,
  refresh1688Source,
  reviewListingPackage,
  runListingDryRun,
  type ListingPackage,
  type MasterProduct,
} from "./api";

export type LifecycleStep = "sources" | "mapping" | "pricing" | "content" | "package";
type Props = {
  product: MasterProduct;
  onChanged: () => Promise<void>;
  initialStep?: LifecycleStep;
};
const rows = (value?: string) =>
  (value ?? "").split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
const objectJson = (value?: string) => {
  if (!value?.trim()) return {};
  const parsed: unknown = JSON.parse(value);
  if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") {
    throw new Error("JSON_OBJECT_REQUIRED");
  }
  return parsed as Record<string, unknown>;
};

export function ProductLifecyclePanel({ product, onChanged, initialStep = "sources" }: Props) {
  const navigate = useNavigate();
  const { organizationSlug, businessSpaceSlug } = useParams();
  const queryClient = useQueryClient();
  const packages = useQuery({
    queryKey: ["merchandising", "listing-packages"],
    queryFn: ({ signal }) => listListingPackages(signal),
  });
  const productPackages =
    packages.data?.items.filter((item) => item.product_id === product.id) ?? [];
  const refresh = async () => {
    await Promise.all([
      onChanged(),
      queryClient.invalidateQueries({
        queryKey: ["merchandising", "listing-packages"],
      }),
    ]);
  };
  const failure = () => message.error("操作未完成，请核对输入和当前业务门禁");
  const source = useMutation({
    mutationFn: (value: Record<string, string | number | boolean>) =>
      addProductSource(product.id, {
        source_type: String(value.source_type),
        external_id: String(value.external_id),
        url: String(value.url || "") || undefined,
        supplier_name: String(value.supplier_name || "") || undefined,
        is_primary: Boolean(value.is_primary),
        purchase_price: String(value.purchase_price || "") || undefined,
        currency: "CNY",
        priority: Number(value.priority || 100),
        source_snapshot: {},
      }),
    onSuccess: refresh,
    onError: failure,
  });
  const sourceRefresh = useMutation({
    mutationFn: (value: { source_id: string; snapshot_id: string }) =>
      refresh1688Source(product.id, value.source_id, value.snapshot_id),
    onSuccess: async (result) => {
      message.success(
        result.differences.length
          ? `已生成 ${result.differences.length} 项差异，标准商品未被覆盖`
          : "新快照与已接受版本一致",
      );
      await refresh();
    },
    onError: failure,
  });
  const mapping = useMutation({
    mutationFn: (value: Record<string, string | boolean>) =>
      mapOzonProduct(product.id, {
        category_id: String(value.category_id),
        type_id: String(value.type_id),
        attributes: objectJson(String(value.attributes_json || "")),
        required_attribute_ids: rows(String(value.required_attribute_ids || "")),
        validate_with_ozon: Boolean(value.validate_with_ozon),
        store_reference: String(value.store_reference || "") || undefined,
      }),
    onSuccess: async (result) => {
      if (result.readiness.ready) message.success("Ozon 类目与必填属性校验通过");
      else message.warning(`仍被阻塞：${result.readiness.blockers.join("、")}`);
      await refresh();
    },
    onError: failure,
  });
  const pricing = useMutation({
    mutationFn: (value: Record<string, string>) =>
      createPricingQuote(value.variant_id, {
        platform: "OZON",
        currency: "RUB",
        exchange_rate: String(value.exchange_rate),
        platform_fee_rate: String(value.platform_fee_rate),
        logistics_cost: String(value.logistics_cost),
        target_margin_rate: String(value.target_margin_rate),
        sale_price: String(value.sale_price || "") || undefined,
        weight_g: String(value.weight_g),
        domestic_shipping_cost: String(value.domestic_shipping_cost || "0"),
        packaging_cost: String(value.packaging_cost || "0"),
        other_cost: String(value.other_cost || "0"),
        minimum_margin_rate: String(value.minimum_margin_rate),
      }),
    onSuccess: (result) =>
      result.gate.passed
        ? message.success(`利润门禁通过，建议售价 ${result.recommended_price} RUB`)
        : message.warning("利润低于最低阈值，已阻止进入待刊登池"),
    onError: failure,
  });
  const createPackage = useMutation({
    mutationFn: (value: Record<string, string>) =>
      createListingPackage(product.id, {
        platform: "OZON",
        title: value.title,
        description: value.description,
        bullet_points: rows(value.bullet_points),
        image_urls: rows(value.image_urls),
        content_provider: "AI_ASSISTED",
      }),
    onSuccess: async (result) => {
      result.status === "BLOCKED"
        ? message.warning("商品包已保存，但仍有门禁阻塞")
        : message.success("商品包已进入人工审核");
      await refresh();
    },
    onError: failure,
  });
  const packageAction = useMutation({
    mutationFn: ({
      action,
      item,
    }: {
      action: "approve" | "reject" | "freeze";
      item: ListingPackage;
    }) =>
      action === "freeze"
        ? freezeListingPackage(item.id)
        : reviewListingPackage(
            item.id,
            action === "approve" ? "APPROVE" : "REJECT",
            action === "reject" ? "人工审核驳回" : "",
          ),
    onSuccess: refresh,
    onError: failure,
  });
  const dryRun = useMutation({
    mutationFn: (value: { package_id: string; store_reference: string }) =>
      runListingDryRun(value.package_id, value.store_reference),
    onSuccess: (result) =>
      result.status === "READY"
        ? message.success("字段级 dry-run 通过，Ozon 写入调用数为 0")
        : message.warning(
            result.field_results
              .filter((item) => !item.passed)
              .map((item) => `${item.field}:${item.code}`)
              .join("；"),
          ),
    onError: failure,
  });
  const sourceProductId =
    product.sources
      .map((item) => item.source_snapshot.source_product_id)
      .find((value): value is string => typeof value === "string") ?? null;
  const path = (suffix: string) =>
    `/o/${organizationSlug}/w/${businessSpaceSlug}/${suffix}`;
  const numberFields = [
    ["weight_g", "实际重量（g）"],
    ["exchange_rate", "人民币→卢布汇率"],
    ["platform_fee_rate", "平台费率"],
    ["logistics_cost", "跨境物流（RUB）"],
    ["domestic_shipping_cost", "国内运费（CNY）"],
    ["packaging_cost", "包装费（CNY）"],
    ["other_cost", "其他成本（CNY）"],
    ["target_margin_rate", "目标毛利率"],
    ["minimum_margin_rate", "最低毛利门禁"],
    ["sale_price", "试算售价（可空）"],
  ];

  return (
    <Space orientation="vertical" size={16} style={{ width: "100%" }}>
      <Alert
        showIcon
        type={product.readiness.listing_ready ? "success" : "warning"}
        title={
          product.readiness.listing_ready
            ? "存在已冻结待刊登商品包"
            : "仍有业务门禁未通过"
        }
        description="Ozon 仅执行查询和字段 dry-run，不产生任何商品写入。"
      />
      <Descriptions
        bordered
        size="small"
        column={1}
        items={[
          { key: "status", label: "生命周期", children: product.status },
          {
            key: "platform",
            label: "目标平台",
            children: product.readiness.mapped_platforms.join("、") || "待配置",
          },
          { key: "version", label: "并发版本", children: `v${product.row_version}` },
          {
            key: "revisions",
            label: "审计修订",
            children: `${product.revisions.length} 条`,
          },
        ]}
      />
      <Tabs
        defaultActiveKey={initialStep}
        items={[
          {
            key: "sources",
            label: "1. 主备货源",
            children: (
              <Space orientation="vertical" style={{ width: "100%" }}>
                {product.sources.map((item) => (
                  <Card size="small" key={item.id}>
                    <Flex justify="space-between" wrap>
                      <span>
                        <Tag color={item.is_primary ? "blue" : undefined}>
                          {item.is_primary ? "主货源" : `备用 ${item.priority}`}
                        </Tag>
                        {item.source_type} · {item.supplier_name ?? item.external_id}
                      </span>
                      <span>
                        {item.purchase_price
                          ? `${item.purchase_price} ${item.currency}`
                          : "成本待补充"}
                      </span>
                    </Flex>
                  </Card>
                ))}
                <Form
                  layout="vertical"
                  initialValues={{
                    source_type: "1688",
                    priority: 100,
                    is_primary: false,
                  }}
                  onFinish={(value) => source.mutate(value)}
                >
                  <Flex gap={10} wrap>
                    <Form.Item name="source_type" label="类型" rules={[{ required: true }]}>
                      <Select
                        style={{ width: 140 }}
                        options={[
                          { value: "1688" },
                          { value: "SELF_OWNED", label: "自有供应链" },
                          { value: "OTHER", label: "其他" },
                        ]}
                      />
                    </Form.Item>
                    <Form.Item name="external_id" label="外部货号" rules={[{ required: true }]}>
                      <Input style={{ width: 180 }} />
                    </Form.Item>
                    <Form.Item name="supplier_name" label="供应商">
                      <Input style={{ width: 160 }} />
                    </Form.Item>
                    <Form.Item name="purchase_price" label="采购价">
                      <InputNumber stringMode min="0" style={{ width: 120 }} />
                    </Form.Item>
                    <Form.Item name="priority" label="优先级">
                      <InputNumber min={1} max={9999} style={{ width: 100 }} />
                    </Form.Item>
                    <Form.Item name="is_primary" label="角色">
                      <Select
                        style={{ width: 130 }}
                        options={[
                          { value: false, label: "备用货源" },
                          { value: true, label: "设为主货源" },
                        ]}
                      />
                    </Form.Item>
                  </Flex>
                  <Form.Item name="url" label="货源链接">
                    <Input />
                  </Form.Item>
                  <Button type="primary" htmlType="submit" loading={source.isPending}>
                    保存货源关系
                  </Button>
                </Form>
                <Form
                  layout="inline"
                  onFinish={(value) => sourceRefresh.mutate(value)}
                >
                  <Form.Item name="source_id" label="1688 货源" rules={[{ required: true }]}>
                    <Select
                      style={{ width: 220 }}
                      options={product.sources
                        .filter((item) => item.source_type === "1688")
                        .map((item) => ({
                          value: item.id,
                          label: item.supplier_name ?? item.external_id,
                        }))}
                    />
                  </Form.Item>
                  <Form.Item name="snapshot_id" label="新快照 ID" rules={[{ required: true }]}>
                    <Input style={{ width: 260 }} />
                  </Form.Item>
                  <Button htmlType="submit" loading={sourceRefresh.isPending}>
                    生成差异（不覆盖）
                  </Button>
                </Form>
              </Space>
            ),
          },
          {
            key: "mapping",
            label: "2. Ozon 类目属性",
            children: (
              <Form
                layout="vertical"
                initialValues={{ validate_with_ozon: true }}
                onFinish={(value) => mapping.mutate(value)}
              >
                <Flex gap={10} wrap>
                  <Form.Item name="category_id" label="真实类目 ID" rules={[{ required: true }]}>
                    <Input style={{ width: 200 }} />
                  </Form.Item>
                  <Form.Item name="type_id" label="商品类型 ID" rules={[{ required: true }]}>
                    <Input style={{ width: 200 }} />
                  </Form.Item>
                  <Form.Item name="store_reference" label="测试店铺" rules={[{ required: true }]}>
                    <Input style={{ width: 200 }} />
                  </Form.Item>
                  <Form.Item name="validate_with_ozon" label="校验">
                    <Select
                      style={{ width: 190 }}
                      options={[{ value: true, label: "Ozon 真实只读接口" }]}
                    />
                  </Form.Item>
                </Flex>
                <Form.Item
                  name="attributes_json"
                  label="属性值 JSON（属性 ID → 值）"
                  rules={[{ required: true }]}
                >
                  <Input.TextArea rows={5} placeholder={'{"85": "示例值"}'} />
                </Form.Item>
                <Form.Item name="required_attribute_ids" label="补充必填属性 ID（每行一个）">
                  <Input.TextArea rows={2} />
                </Form.Item>
                <Button type="primary" htmlType="submit" loading={mapping.isPending}>
                  读取真实类目契约并校验
                </Button>
              </Form>
            ),
          },
          {
            key: "pricing",
            label: "3. 利润定价",
            children: (
              <Form
                layout="vertical"
                initialValues={{
                  exchange_rate: "12.5",
                  platform_fee_rate: "0.15",
                  logistics_cost: "300",
                  target_margin_rate: "0.20",
                  minimum_margin_rate: "0.10",
                  domestic_shipping_cost: "0",
                  packaging_cost: "0",
                  other_cost: "0",
                }}
                onFinish={(value) => pricing.mutate(value)}
              >
                <Form.Item name="variant_id" label="SKU" rules={[{ required: true }]}>
                  <Select
                    options={product.variants.map((item) => ({
                      value: item.id,
                      label: item.sku_code,
                    }))}
                  />
                </Form.Item>
                <Flex gap={10} wrap>
                  {numberFields.map(([name, label]) => (
                    <Form.Item
                      name={name}
                      label={label}
                      key={name}
                      rules={name === "sale_price" ? [] : [{ required: true }]}
                    >
                      <InputNumber stringMode min="0" style={{ width: 170 }} />
                    </Form.Item>
                  ))}
                </Flex>
                <Button type="primary" htmlType="submit" loading={pricing.isPending}>
                  计算利润并执行门禁
                </Button>
              </Form>
            ),
          },
          {
            key: "content",
            label: "4. 俄语内容与 AI 图片",
            children: sourceProductId ? (
              <Space wrap>
                <Button onClick={() => navigate(path(`products/${sourceProductId}/facts`))}>
                  事实与属性确认
                </Button>
                <Button
                  onClick={() =>
                    navigate(path(`content/drafts?productId=${sourceProductId}`))
                  }
                >
                  生成并审核俄语内容
                </Button>
                <Button
                  onClick={() =>
                    navigate(path(`content/images?productId=${sourceProductId}`))
                  }
                >
                  AI 图片、失败恢复与冻结
                </Button>
              </Space>
            ) : (
              <Alert
                type="warning"
                title="自有供应链商品尚未关联事实资产"
                description="先建立自有商品事实包，才能复用事实约束的内容与图片流程。"
              />
            ),
          },
          {
            key: "package",
            label: "5. 审核、冻结与 dry-run",
            children: (
              <Space orientation="vertical" style={{ width: "100%" }}>
                <Form layout="vertical" onFinish={(value) => createPackage.mutate(value)}>
                  <Form.Item name="title" label="俄语标题" rules={[{ required: true }]}>
                    <Input />
                  </Form.Item>
                  <Form.Item name="bullet_points" label="俄语卖点（每行一个）">
                    <Input.TextArea rows={3} />
                  </Form.Item>
                  <Form.Item name="description" label="俄语描述" rules={[{ required: true }]}>
                    <Input.TextArea rows={5} />
                  </Form.Item>
                  <Form.Item name="image_urls" label="已冻结图片地址（每行一个）" rules={[{ required: true }]}>
                    <Input.TextArea rows={3} />
                  </Form.Item>
                  <Button type="primary" htmlType="submit" loading={createPackage.isPending}>
                    生成待刊登商品包
                  </Button>
                </Form>
                <Table<ListingPackage>
                  rowKey="id"
                  pagination={false}
                  dataSource={productPackages}
                  columns={[
                    { title: "状态", dataIndex: "status", render: (value) => <Tag>{value}</Tag> },
                    {
                      title: "摘要",
                      dataIndex: "digest",
                      render: (value: string) => value.slice(0, 12),
                    },
                    {
                      title: "操作",
                      render: (_, item) => (
                        <Space wrap>
                          <Button
                            disabled={item.status !== "PENDING_REVIEW"}
                            onClick={() => packageAction.mutate({ action: "approve", item })}
                          >
                            人工批准
                          </Button>
                          <Button
                            disabled={item.status !== "PENDING_REVIEW"}
                            onClick={() => packageAction.mutate({ action: "reject", item })}
                          >
                            驳回
                          </Button>
                          <Button
                            type="primary"
                            disabled={item.status !== "APPROVED"}
                            onClick={() => packageAction.mutate({ action: "freeze", item })}
                          >
                            冻结
                          </Button>
                        </Space>
                      ),
                    },
                  ]}
                />
                <Form layout="inline" onFinish={(value) => dryRun.mutate(value)}>
                  <Form.Item name="package_id" label="冻结商品包" rules={[{ required: true }]}>
                    <Select
                      style={{ width: 250 }}
                      options={productPackages
                        .filter((item) => item.status === "FROZEN")
                        .map((item) => ({
                          value: item.id,
                          label: item.digest.slice(0, 16),
                        }))}
                    />
                  </Form.Item>
                  <Form.Item name="store_reference" label="测试店铺" rules={[{ required: true }]}>
                    <Input style={{ width: 190 }} />
                  </Form.Item>
                  <Button htmlType="submit" loading={dryRun.isPending}>
                    运行 dry-run（零写入）
                  </Button>
                </Form>
              </Space>
            ),
          },
        ]}
      />
      <Typography.Text type="secondary">
        上游成本、规格或属性变化后，已批准和已冻结商品包自动变为 STALE，必须重新审核。
      </Typography.Text>
    </Space>
  );
}
