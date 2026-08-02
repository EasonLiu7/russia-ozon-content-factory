import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Collapse,
  Descriptions,
  Empty,
  Flex,
  Form,
  Image,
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
  createShippingRate,
  createListingPackage,
  createPricingQuote,
  freezeListingPackage,
  getPricingPolicy,
  listListingPackages,
  listShippingRates,
  mapOzonProduct,
  generateAutomationDraft,
  refresh1688Source,
  reviewListingPackage,
  runListingDryRun,
  updateAutomationDraft,
  updateProductSource,
  upsertPricingOverride,
  upsertPricingPolicy,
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

function PricingConfiguration({ product }: { product: MasterProduct }) {
  const queryClient = useQueryClient();
  const policy = useQuery({
    queryKey: ["merchandising", "pricing-policy", "OZON"],
    queryFn: ({ signal }) => getPricingPolicy(signal),
    retry: false,
  });
  const rates = useQuery({
    queryKey: ["merchandising", "shipping-rates", "OZON"],
    queryFn: ({ signal }) => listShippingRates(signal),
  });
  const savePolicy = useMutation({
    mutationFn: (value: Record<string, unknown>) => upsertPricingPolicy({
      ...value,
      expected_row_version: policy.data?.row_version,
    }),
    onSuccess: async () => {
      message.success("组织定价模板已保存，后续 SKU 可继承并覆盖");
      await queryClient.invalidateQueries({ queryKey: ["merchandising", "pricing-policy"] });
    },
    onError: () => message.error("定价模板保存失败，请刷新版本后重试"),
  });
  const saveRate = useMutation({
    mutationFn: (value: Record<string, unknown>) => createShippingRate(value),
    onSuccess: async () => {
      message.success("物流报价线路已保存");
      await queryClient.invalidateQueries({ queryKey: ["merchandising", "shipping-rates"] });
    },
    onError: () => message.error("物流线路保存失败，请检查线路编号是否重复"),
  });
  const saveOverride = useMutation({
    mutationFn: (value: Record<string, unknown>) => upsertPricingOverride(
      String(value.variant_id),
      {
        target_margin_rate: value.target_margin_rate || null,
        minimum_margin_rate: value.minimum_margin_rate || null,
        minimum_profit_cny: value.minimum_profit_cny || null,
        manual_sale_price: value.manual_sale_price || null,
        shipping_rate_id: value.shipping_rate_id || null,
      },
    ),
    onSuccess: () => message.success("SKU 定价覆盖已保存，利润门禁将按覆盖值重算"),
    onError: () => message.error("SKU 定价覆盖保存失败"),
  });
  const policyValues = {
    exchange_rate: "12.5",
    exchange_fluctuation_rate: "0.03",
    platform_fee_rate: "0.15",
    target_margin_rate: "0.20",
    minimum_margin_rate: "0.10",
    minimum_profit_cny: "5",
    domestic_shipping_cost_cny: "0",
    packaging_cost_cny: "0",
    label_fee_cny: "0",
    other_cost_cny: "0",
    price_rounding_step: "1",
    currency: "RUB",
    ...(policy.data?.settings ?? {}),
    name: policy.data?.name ?? "Ozon 俄罗斯标准策略",
  };
  return (
    <Collapse
      items={[{
        key: "pricing-configuration",
        label: `正式定价配置中心（组织模板 ${policy.data ? `v${policy.data.row_version}` : "未创建"} · 物流线路 ${rates.data?.total ?? 0}）`,
        children: (
          <Space orientation="vertical" size={16} style={{ width: "100%" }}>
            <Alert type="info" showIcon title="模板、线路与 SKU 覆盖均可编辑并保留版本" description="先维护组织默认公式与可用物流报价，再对特殊 SKU 设置差异；单次利润试算仍允许人工修改最终售价。" />
            <Form key={`policy-${policy.data?.row_version ?? 0}`} layout="vertical" initialValues={policyValues} onFinish={(value) => savePolicy.mutate(value)}>
              <Form.Item name="name" label="模板名称" rules={[{ required: true }]}><Input /></Form.Item>
              <Flex gap={10} wrap>
                {["exchange_rate", "exchange_fluctuation_rate", "platform_fee_rate", "target_margin_rate", "minimum_margin_rate", "minimum_profit_cny", "domestic_shipping_cost_cny", "packaging_cost_cny", "label_fee_cny", "other_cost_cny", "price_rounding_step"].map((name) => (
                  <Form.Item key={name} name={name} label={name}><InputNumber stringMode min="0" style={{ width: 180 }} /></Form.Item>
                ))}
              </Flex>
              <Button htmlType="submit" loading={savePolicy.isPending}>保存组织定价模板</Button>
            </Form>
            <Form layout="vertical" initialValues={{ destination: "RU", enabled: true, minimum_weight_g: "0", per_kg_cost: "0" }} onFinish={(value) => saveRate.mutate(value)}>
              <Flex gap={10} wrap>
                <Form.Item name="route_code" label="线路编号" rules={[{ required: true }]}><Input /></Form.Item>
                <Form.Item name="name" label="线路名称" rules={[{ required: true }]}><Input /></Form.Item>
                <Form.Item name="base_cost" label="基础运费（RUB）" rules={[{ required: true }]}><InputNumber stringMode min="0" /></Form.Item>
                <Form.Item name="per_kg_cost" label="每公斤增量（RUB）"><InputNumber stringMode min="0" /></Form.Item>
                <Form.Item name="maximum_weight_g" label="最大重量（g）"><InputNumber stringMode min="0" /></Form.Item>
              </Flex>
              <Button htmlType="submit" loading={saveRate.isPending}>新增物流报价线路</Button>
            </Form>
            <Form layout="vertical" onFinish={(value) => saveOverride.mutate(value)}>
              <Flex gap={10} wrap>
                <Form.Item name="variant_id" label="SKU" rules={[{ required: true }]}><Select style={{ width: 220 }} options={product.variants.map((item) => ({ value: item.id, label: item.sku_code }))} /></Form.Item>
                <Form.Item name="shipping_rate_id" label="指定线路"><Select allowClear style={{ width: 220 }} options={(rates.data?.items ?? []).map((item) => ({ value: item.id, label: `${item.route_code} · ${item.name}` }))} /></Form.Item>
                <Form.Item name="target_margin_rate" label="目标毛利覆盖"><InputNumber stringMode min="0" /></Form.Item>
                <Form.Item name="minimum_profit_cny" label="最低利润覆盖（CNY）"><InputNumber stringMode min="0" /></Form.Item>
                <Form.Item name="manual_sale_price" label="人工最终售价（RUB）"><InputNumber stringMode min="0" /></Form.Item>
              </Flex>
              <Button htmlType="submit" loading={saveOverride.isPending}>保存 SKU 覆盖</Button>
            </Form>
          </Space>
        ),
      }]}
    />
  );
}

export function ProductLifecyclePanel({ product, onChanged, initialStep = "sources" }: Props) {
  const navigate = useNavigate();
  const { organizationSlug, workspaceSlug, businessSpaceSlug } = useParams();
  const queryClient = useQueryClient();
  const automationState = product.automation ?? {};
  const primarySource = product.sources.find((item) => item.is_primary);
  const sourceImages = automationState.source_images ?? primarySource?.business_data?.images ?? [];
  const [mappingForm] = Form.useForm();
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
  const sourceUpdate = useMutation({
    mutationFn: (value: Record<string, unknown>) =>
      updateProductSource(product.id, String(value.source_id), {
        expected_row_version: Number(value.expected_row_version),
        title: String(value.title || ""),
        supplier_name: String(value.supplier_name || "") || undefined,
        purchase_price: String(value.purchase_price || "") || undefined,
        weight_g: String(value.weight_g || "") || undefined,
        dimensions_cm: value.length_cm || value.width_cm || value.height_cm ? {
          length: String(value.length_cm || "0"),
          width: String(value.width_cm || "0"),
          height: String(value.height_cm || "0"),
        } : undefined,
        images: rows(String(value.images || "")),
        specifications: objectJson(String(value.specifications_json || "{}")),
        priority: Number(value.priority || 100),
      }),
    onSuccess: async () => {
      message.success("货源业务资料已保存，新版本已进入审计记录");
      await refresh();
    },
    onError: failure,
  });
  const automation = useMutation({
    mutationFn: () => generateAutomationDraft(product.id, product.row_version),
    onSuccess: async (result) => {
      result.automation.content_status === "GENERATED"
        ? message.success("已根据来源事实自动生成俄罗斯市场内容")
        : message.warning(`自动内容未完成：${result.automation.content_error_code ?? "未知错误"}，可重试或人工接管`);
      await refresh();
    },
    onError: failure,
  });
  const automationEdit = useMutation({
    mutationFn: (value: Record<string, string>) =>
      updateAutomationDraft(product.id, {
        expected_row_version: product.row_version,
        title: value.title,
        bullet_points: rows(value.bullet_points),
        description: value.description,
        image_urls: rows(value.image_urls),
      }),
    onSuccess: async () => {
      message.success("人工修订已保存并保留审计版本");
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
        minimum_profit_cny: String(value.minimum_profit_cny || "0"),
        exchange_fluctuation_rate: String(value.exchange_fluctuation_rate || "0"),
        label_fee_cny: String(value.label_fee_cny || "0"),
        price_rounding_step: String(value.price_rounding_step || "1"),
        logistics_route_id: String(value.logistics_route_id || "") || undefined,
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
    `/o/${organizationSlug}/w/${workspaceSlug ?? businessSpaceSlug}/${suffix}`;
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
    ["minimum_profit_cny", "最低利润门禁（CNY）"],
    ["exchange_fluctuation_rate", "汇率波动保护率"],
    ["label_fee_cny", "贴标费（CNY）"],
    ["price_rounding_step", "卢布取整步长"],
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
            label: "来源与事实",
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
                    <Form
                      key={`${item.id}-${item.row_version}`}
                      layout="vertical"
                      initialValues={{
                        source_id: item.id,
                        expected_row_version: item.row_version ?? 1,
                        title: item.business_data?.title ?? product.name,
                        supplier_name: item.supplier_name,
                        purchase_price: item.purchase_price,
                        weight_g: item.business_data?.weight_g,
                        length_cm: item.business_data?.dimensions_cm?.length,
                        width_cm: item.business_data?.dimensions_cm?.width,
                        height_cm: item.business_data?.dimensions_cm?.height,
                        priority: item.priority,
                        images: (item.business_data?.images ?? []).join("\n"),
                        specifications_json: JSON.stringify(item.business_data?.specifications ?? {}, null, 2),
                      }}
                      onFinish={(value) => sourceUpdate.mutate(value)}
                    >
                      <Form.Item name="source_id" hidden><Input /></Form.Item>
                      <Form.Item name="expected_row_version" hidden><Input /></Form.Item>
                      <Flex gap={10} wrap>
                        <Form.Item name="title" label="来源商品标题" rules={[{ required: true }]}>
                          <Input style={{ width: 320 }} />
                        </Form.Item>
                        <Form.Item name="supplier_name" label="供应商">
                          <Input style={{ width: 190 }} />
                        </Form.Item>
                        <Form.Item name="purchase_price" label="采购价">
                          <InputNumber stringMode min="0" style={{ width: 130 }} />
                        </Form.Item>
                        <Form.Item name="weight_g" label="重量（g）">
                          <InputNumber stringMode min="0" style={{ width: 130 }} />
                        </Form.Item>
                        <Form.Item name="length_cm" label="长（cm）"><InputNumber stringMode min="0" style={{ width: 100 }} /></Form.Item>
                        <Form.Item name="width_cm" label="宽（cm）"><InputNumber stringMode min="0" style={{ width: 100 }} /></Form.Item>
                        <Form.Item name="height_cm" label="高（cm）"><InputNumber stringMode min="0" style={{ width: 100 }} /></Form.Item>
                        <Form.Item name="priority" label="货源优先级">
                          <InputNumber min={1} max={9999} style={{ width: 120 }} />
                        </Form.Item>
                      </Flex>
                      <Form.Item name="images" label="来源图片（每行一个，可人工增删）">
                        <Input.TextArea rows={2} />
                      </Form.Item>
                      <Form.Item name="specifications_json" label="来源规格与属性（可人工校正 JSON）">
                        <Input.TextArea rows={3} />
                      </Form.Item>
                      <Button htmlType="submit" loading={sourceUpdate.isPending}>保存货源新版本</Button>
                    </Form>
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
            label: "平台版本与类目属性",
            children: (
              <Form
                form={mappingForm}
                layout="vertical"
                initialValues={{ validate_with_ozon: true }}
                onFinish={(value) => mapping.mutate(value)}
              >
                {automationState.category_candidates?.length ? (
                  <Alert
                    style={{ marginBottom: 16 }}
                    type="info"
                    showIcon
                    title={`系统已根据“${automationState.category_query}”检索真实 Ozon 类目`}
                    description={(
                      <Space orientation="vertical" size={6}>
                        <Typography.Text>推荐只预填，不会在低置信度下静默提交。运营确认后再读取属性契约。</Typography.Text>
                        {automationState.category_candidates.slice(0, 3).map((item) => (
                          <Button
                            key={`${item.category_id}:${item.type_id}`}
                            size="small"
                            onClick={() => mappingForm.setFieldsValue({ category_id: item.category_id, type_id: item.type_id })}
                          >
                            采用 {item.category_name} / {item.type_name}
                          </Button>
                        ))}
                      </Space>
                    )}
                  />
                ) : null}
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
            label: "利润与定价",
            children: (
              <Space orientation="vertical" size={16} style={{ width: "100%" }}>
                <PricingConfiguration product={product} />
                <Card size="small" title="单 SKU 即时报价与利润门禁">
                <Form
                layout="vertical"
                initialValues={{
                  exchange_rate: "12.5",
                  platform_fee_rate: "0.15",
                  logistics_cost: "300",
                  target_margin_rate: "0.20",
                  minimum_margin_rate: "0.10",
                  minimum_profit_cny: "5",
                  exchange_fluctuation_rate: "0.03",
                  label_fee_cny: "0",
                  price_rounding_step: "1",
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
                <Form.Item name="logistics_route_id" label="物流线路 ID（可留空，后续按最低成本自动匹配）">
                  <Input placeholder="例如 URAL-MOSCOW-01" />
                </Form.Item>
                <Button type="primary" htmlType="submit" loading={pricing.isPending}>
                  计算利润并执行门禁
                </Button>
                </Form>
                </Card>
              </Space>
            ),
          },
          {
            key: "content",
            label: "目标市场内容与图片",
            children: (
              <Space orientation="vertical" size={14} style={{ width: "100%" }}>
                <Alert
                  type={automationState.content_status === "GENERATED" || automationState.content_status === "MANUALLY_EDITED" ? "success" : "info"}
                  showIcon
                  title="默认自动生产，人工编辑用于校正与接管"
                  description="系统从可编辑货源资料识别商品事实，生成俄罗斯市场俄语标题、卖点和描述；来源图与市场图分开保留。失败不会清空旧版本，可直接重试。"
                />
                <Space wrap>
                  <Button type="primary" loading={automation.isPending} onClick={() => automation.mutate()}>
                    {automationState.content_status ? "重新自动生成" : "自动生成俄罗斯市场内容"}
                  </Button>
                  {sourceProductId ? (
                    <Button onClick={() => navigate(path(`content/images?productId=${sourceProductId}`))}>
                      自动生成并审核市场图片
                    </Button>
                  ) : <Tag color="warning">自有商品图片生成待建立事实资产</Tag>}
                  {automationState.content_error_code ? <Tag color="error">{automationState.content_error_code}</Tag> : null}
                </Space>
                {automationState.steps ? (
                  <Flex gap={8} wrap>
                    {Object.entries(automationState.steps).map(([key, step]) => (
                      <Tag key={key} color={step.status === "COMPLETED" ? "success" : step.status?.includes("FAILED") ? "error" : "processing"}>
                        {key} · {step.status}
                      </Tag>
                    ))}
                  </Flex>
                ) : null}
                <Flex gap={20} wrap>
                  <Card size="small" title="来源图片（保留，不会被生成图覆盖）" style={{ flex: "1 1 360px" }}>
                    <Image.PreviewGroup>
                      <Flex gap={8} wrap>
                        {sourceImages.map((url) => (
                          <Image key={url} src={url} width={88} height={88} style={{ objectFit: "cover" }} />
                        ))}
                      </Flex>
                    </Image.PreviewGroup>
                    {!sourceImages.length ? <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="来源图缺失，请先维护货源图片" /> : null}
                  </Card>
                  <Card size="small" title="俄罗斯市场图片（自动任务后可人工替换和排序）" style={{ flex: "1 1 360px" }}>
                    <Image.PreviewGroup>
                      <Flex gap={8} wrap>
                        {(automationState.image_urls ?? []).map((url) => (
                          <Image key={url} src={url} width={88} height={88} style={{ objectFit: "cover" }} />
                        ))}
                      </Flex>
                    </Image.PreviewGroup>
                    {!automationState.image_urls?.length ? <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="等待图片任务生成或人工选择" /> : null}
                  </Card>
                </Flex>
                {automationState.title ? (
                  <Form
                    name={`automation-edit-${product.id}`}
                    key={`automation-${product.row_version}`}
                    layout="vertical"
                    initialValues={{
                      title: automationState.title,
                      bullet_points: (automationState.bullet_points ?? []).join("\n"),
                      description: automationState.description,
                      image_urls: (automationState.image_urls ?? []).join("\n"),
                    }}
                    onFinish={(value) => automationEdit.mutate(value)}
                  >
                    <Form.Item name="title" label="自动生成的俄语标题（允许人工修订）" rules={[{ required: true }]}><Input /></Form.Item>
                    <Form.Item name="bullet_points" label="自动生成的俄语卖点（每行一个）" rules={[{ required: true }]}><Input.TextArea rows={4} /></Form.Item>
                    <Form.Item name="description" label="自动生成的俄语描述（允许人工修订）" rules={[{ required: true }]}><Input.TextArea rows={7} /></Form.Item>
                    <Form.Item name="image_urls" label="已审核市场图片（不是来源图；每行一个）"><Input.TextArea rows={3} /></Form.Item>
                    <Button htmlType="submit" loading={automationEdit.isPending}>保存人工修订版本</Button>
                  </Form>
                ) : <Empty description="尚未生成目标市场内容，不要求用户从空白开始填写" />}
              </Space>
            ),
          },
          {
            key: "package",
            label: "发布准备与 Dry-run",
            children: (
              <Space orientation="vertical" style={{ width: "100%" }}>
                <Alert type="info" showIcon title="刊登包读取上一步自动内容" description="这里是审核与冻结，不再要求从空白重复填写；必要时仍可在冻结前人工修订。" />
                <Form
                  name={`listing-package-${product.id}`}
                  key={`listing-${product.row_version}`}
                  layout="vertical"
                  initialValues={{
                    title: automationState.title,
                    bullet_points: (automationState.bullet_points ?? []).join("\n"),
                    description: automationState.description,
                    image_urls: (automationState.image_urls ?? []).join("\n"),
                  }}
                  onFinish={(value) => createPackage.mutate(value)}
                >
                  <Form.Item name="title" label="待冻结俄语标题" rules={[{ required: true }]}>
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
                  <Button type="primary" htmlType="submit" disabled={!automationState.title} loading={createPackage.isPending}>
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
