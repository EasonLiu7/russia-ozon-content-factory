import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Drawer,
  Empty,
  Flex,
  Form,
  Input,
  InputNumber,
  Modal,
  Progress,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  BadgeCheck,
  CircleDollarSign,
  GitCompareArrows,
  PackageCheck,
  ShieldAlert,
  ShieldCheck,
  Store,
} from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router";

import { CapabilityImplementationNotice } from "@/app-shell/CapabilityImplementationNotice";
import { listContentPackages } from "@/features/content/api";
import { listImagePackages } from "@/features/images/api";

import {
  addProductSource,
  createListingPackage,
  createPricingQuote,
  freezeListingPackage,
  listListingPackages,
  listMasterProducts,
  mapOzonProduct,
  refresh1688Source,
  reviewListingPackage,
  runListingDryRun,
  searchOzonCategories,
  type ListingPackage,
  type MasterProduct,
  type ProductSource,
} from "./api";
import { AttributeFieldRenderer } from "./AttributeFieldRenderer";
import { CostWaterfall } from "./CostWaterfall";
import { ProductIdentity } from "./ProductIdentity";
import { WorkflowNavigator } from "./WorkflowNavigator";

const blockerLabels: Record<string, string> = {
  PRIMARY_SOURCE_REQUIRED: "缺少主货源",
  PLATFORM_MAPPING_REQUIRED: "缺少平台类目映射",
  PRICING_QUOTE_REQUIRED: "缺少 SKU 定价",
  LOW_MARGIN_BLOCKED: "毛利低于最低门槛",
  REQUIRED_ATTRIBUTES_MISSING: "缺少必填属性",
  TITLE_REQUIRED: "缺少俄语标题",
  DESCRIPTION_REQUIRED: "缺少俄语描述",
  IMAGE_REQUIRED: "缺少商品图片",
  CONTENT_PACKAGE_MISMATCH: "内容版本不属于当前商品或当前组织",
  IMAGE_PACKAGE_MISMATCH: "图片版本不属于当前商品或当前组织",
  PLATFORM_MAPPING_CHANGED: "平台属性已变化",
  PRICING_CHANGED: "成本或定价已变化",
};

const labelBlocker = (value: string) => blockerLabels[value] ?? value;
const listValue = (value: unknown) => Array.isArray(value) ? value.map(String) : [];
const numberValue = (value: unknown) => Number(value ?? 0);
const textValue = (value: unknown) => String(value ?? "—");
const lines = (value?: string) => (value ?? "").split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
function PageHeader({ eyebrow, title, description, extra }: {
  eyebrow: string;
  title: string;
  description: string;
  extra?: ReactNode;
}) {
  return (
    <Flex justify="space-between" align="end" gap={16} wrap>
      <div>
        <Typography.Text type="secondary">{eyebrow}</Typography.Text>
        <Typography.Title level={2} style={{ margin: "6px 0" }}>{title}</Typography.Title>
        <Typography.Paragraph type="secondary" style={{ maxWidth: 920, marginBottom: 0 }}>
          {description}
        </Typography.Paragraph>
      </div>
      {extra}
    </Flex>
  );
}

function Page({ children }: { children: ReactNode }) {
  return <main style={{ padding: "24px clamp(18px, 3vw, 44px)", width: "100%" }}><Space orientation="vertical" size={20} style={{ width: "100%" }}>{children}</Space></main>;
}

function useProducts() {
  return useQuery({
    queryKey: ["merchandising", "master-products"],
    queryFn: ({ signal }) => listMasterProducts(signal),
  });
}

function usePackages() {
  return useQuery({
    queryKey: ["merchandising", "listing-packages"],
    queryFn: ({ signal }) => listListingPackages(signal),
  });
}

function useRefresh() {
  const client = useQueryClient();
  return () => Promise.all([
    client.invalidateQueries({ queryKey: ["merchandising", "master-products"] }),
    client.invalidateQueries({ queryKey: ["merchandising", "listing-packages"] }),
  ]);
}

export function SourcePairingPage() {
  const products = useProducts();
  const refresh = useRefresh();
  const [selected, setSelected] = useState<MasterProduct | null>(null);
  const [diffResult, setDiffResult] = useState<Array<Record<string, unknown>>>([]);
  const addSource = useMutation({
    mutationFn: (value: Record<string, unknown>) => addProductSource(String(value.product_id), {
      source_type: String(value.source_type), external_id: String(value.external_id),
      url: String(value.url || "") || undefined, supplier_name: String(value.supplier_name || "") || undefined,
      is_primary: Boolean(value.is_primary), purchase_price: String(value.purchase_price || "") || undefined,
      currency: "CNY", priority: Number(value.priority || 100), source_snapshot: {},
    }),
    onSuccess: async () => { message.success("货源关系已保存"); await refresh(); },
  });
  const refreshSource = useMutation({
    mutationFn: (value: { source_id: string; snapshot_id: string }) => {
      if (!selected) throw new Error("未选择商品");
      return refresh1688Source(selected.id, value.source_id, value.snapshot_id);
    },
    onSuccess: async (result) => {
      setDiffResult(result.differences);
      message.success(result.differences.length ? "已生成差异，标准商品未被覆盖" : "来源快照没有变化");
      await refresh();
    },
  });
  const rows = products.data?.items ?? [];
  return <Page>
    <PageHeader eyebrow="商品与内容 / 商品中心" title="货源配对" description="按标准商品管理主货源、备用货源、采购成本与优先级；新快照只生成差异，未经人工处理不会覆盖标准 SPU/SKU。" extra={<Button type="primary" onClick={() => setSelected(products.data?.items[0] ?? null)}>新增货源关系</Button>} />
    <CapabilityImplementationNotice capabilityId="product-hub-035" />
    <Flex gap={16} wrap>
      <Card style={{ flex: 1, minWidth: 220 }}><Statistic title="已绑定货源" value={rows.reduce((sum, product) => sum + product.sources.length, 0)} prefix={<GitCompareArrows size={18} />} /></Card>
      <Card style={{ flex: 1, minWidth: 220 }}><Statistic title="主货源" value={rows.filter((product) => product.sources.some((source) => source.is_primary)).length} /></Card>
      <Card style={{ flex: 1, minWidth: 220 }}><Statistic title="备用货源" value={rows.reduce((sum, product) => sum + product.sources.filter((source) => !source.is_primary).length, 0)} /></Card>
      <Card style={{ flex: 1, minWidth: 220 }}><Statistic title="待处理差异" value={rows.reduce((sum, product) => sum + product.sources.reduce((count, source) => count + listValue(source.source_snapshot.differences).length, 0), 0)} /></Card>
    </Flex>
    <Card styles={{ body: { padding: 0 } }}>
      <Table rowKey="id" loading={products.isLoading} dataSource={rows} scroll={{ x: 1280 }} columns={[
        { title: "标准商品", width: 330, render: (_, product) => <ProductIdentity product={product} /> },
        { title: "主货源采购价", width: 170, render: (_, product) => { const source = product.sources.find((item) => item.is_primary); return source ? <><strong>{source.purchase_price ?? "待补录"} {source.currency}</strong><br /><Typography.Text type="secondary">{source.supplier_name ?? source.external_id}</Typography.Text></> : <Tag color="error">缺少主货源</Tag>; } },
        { title: "备用货源最低价", width: 180, render: (_, product) => { const sources = product.sources.filter((item) => !item.is_primary && item.purchase_price).sort((a, b) => Number(a.purchase_price) - Number(b.purchase_price)); return sources[0] ? `${sources[0].purchase_price} ${sources[0].currency} · ${sources[0].supplier_name ?? sources[0].external_id}` : "—"; } },
        { title: "价差", width: 110, render: (_, product) => { const main = product.sources.find((item) => item.is_primary); const backup = product.sources.filter((item) => !item.is_primary && item.purchase_price).sort((a, b) => Number(a.purchase_price) - Number(b.purchase_price))[0]; return main?.purchase_price && backup?.purchase_price ? `${(Number(backup.purchase_price) - Number(main.purchase_price)).toFixed(2)} CNY` : "—"; } },
        { title: "供货稳定性", width: 150, render: (_, product) => { const values = product.sources.map((source) => numberValue(source.source_snapshot.success_rate)).filter(Boolean); return values.length ? `${(Math.max(...values) * 100).toFixed(0)}%` : <Tag>数据积累中</Tag>; } },
        { title: "供应商 / 货号", width: 180, render: (_, product) => `${product.sources.length} 个已绑定货源` },
        { title: "来源变化", width: 150, render: (_, product) => { const count = product.sources.reduce((sum, source) => sum + listValue(source.source_snapshot.differences).length, 0); return <Tag color={count ? "warning" : "success"}>{count ? `${count} 项待处理` : "无待处理差异"}</Tag>; } },
        { title: "操作", fixed: "right", width: 150, render: (_, product) => <Button type="link" onClick={() => { setSelected(product); setDiffResult([]); }}>打开货源矩阵</Button> },
      ]} />
    </Card>
    <Drawer title={selected ? `货源配置 · ${selected.name}` : "货源配置"} open={Boolean(selected)} onClose={() => setSelected(null)} size="large">
      {selected ? <Space orientation="vertical" size={18} style={{ width: "100%" }}>
        <Card size="small" title="当前主备货源">{selected.sources.length ? selected.sources.map((source) => <Flex key={source.id} justify="space-between" style={{ marginBottom: 8 }}><span><Tag color={source.is_primary ? "blue" : undefined}>{source.is_primary ? "主" : "备"}</Tag>{source.supplier_name ?? source.external_id}</span><span>{source.purchase_price ?? "—"} {source.currency}</span></Flex>) : <Empty description="尚未绑定货源" />}</Card>
        <Form layout="vertical" initialValues={{ product_id: selected.id, source_type: "1688", is_primary: false, priority: 100 }} onFinish={(value) => addSource.mutate(value)}>
          <Form.Item name="product_id" hidden><Input /></Form.Item>
          <Flex gap={10} wrap><Form.Item name="source_type" label="来源类型" rules={[{ required: true }]}><Select style={{ width: 160 }} options={[{ value: "1688" }, { value: "SELF_OWNED", label: "自有供应链" }, { value: "OTHER", label: "其他" }]} /></Form.Item><Form.Item name="external_id" label="外部货号" rules={[{ required: true }]}><Input style={{ width: 190 }} /></Form.Item><Form.Item name="supplier_name" label="供应商"><Input style={{ width: 180 }} /></Form.Item><Form.Item name="purchase_price" label="采购价"><InputNumber stringMode min="0" style={{ width: 130 }} /></Form.Item><Form.Item name="priority" label="优先级"><InputNumber min={1} style={{ width: 100 }} /></Form.Item><Form.Item name="is_primary" label="角色"><Select style={{ width: 130 }} options={[{ value: false, label: "备用货源" }, { value: true, label: "主货源" }]} /></Form.Item></Flex>
          <Form.Item name="url" label="货源链接"><Input /></Form.Item><Button type="primary" htmlType="submit" loading={addSource.isPending}>保存货源关系</Button>
        </Form>
        <Form layout="inline" onFinish={(value) => refreshSource.mutate(value)}><Form.Item name="source_id" label="1688 货源" rules={[{ required: true }]}><Select style={{ width: 230 }} options={selected.sources.filter((item) => item.source_type === "1688").map((item) => ({ value: item.id, label: item.supplier_name ?? item.external_id }))} /></Form.Item><Form.Item name="snapshot_id" label="新快照 ID" rules={[{ required: true }]}><Input style={{ width: 260 }} /></Form.Item><Button htmlType="submit" loading={refreshSource.isPending}>生成差异</Button></Form>
        {diffResult.length ? <Card title="来源变化（不会自动覆盖标准商品）"><Table size="small" rowKey={(_, index) => String(index)} pagination={false} dataSource={diffResult} columns={[{ title: "字段", dataIndex: "field" }, { title: "原值", dataIndex: "before", render: textValue }, { title: "新值", dataIndex: "after", render: textValue }]} /></Card> : null}
      </Space> : null}
    </Drawer>
  </Page>;
}

export function CategoryAttributePage() {
  const products = useProducts();
  const refresh = useRefresh();
  const [selected, setSelected] = useState<MasterProduct | null>(null);
  const [categoryQuery, setCategoryQuery] = useState("");
  const [mappingForm] = Form.useForm();
  const categoryCandidates = useQuery({
    queryKey: ["merchandising", "ozon-category-search", categoryQuery],
    queryFn: ({ signal }) => searchOzonCategories(categoryQuery, signal),
    enabled: categoryQuery.trim().length >= 2,
  });
  const mapping = useMutation({
    mutationFn: (value: Record<string, unknown>) => {
      if (!selected) throw new Error("未选择商品");
      return mapOzonProduct(selected.id, { category_id: String(value.category_id), type_id: String(value.type_id), attributes: (value.attributes as Record<string, unknown>) ?? {}, required_attribute_ids: lines(String(value.required_attribute_ids || "")), validate_with_ozon: true, store_reference: String(value.store_reference || "") || undefined });
    },
    onSuccess: async (result) => { result.readiness.ready ? message.success("类目与必填属性校验通过") : message.warning(result.readiness.blockers.map(labelBlocker).join("、")); await refresh(); },
  });
  const items = products.data?.items ?? [];
  const completion = (product: MasterProduct) => {
    const item = product.platform_mappings.find((value) => value.platform === "OZON");
    if (!item) return { percent: 0, missing: ["类目", "商品类型", "必填属性"] };
    const required = item.attributes.required_attribute_ids ?? [];
    const values = item.attributes.values ?? {};
    const missing = required.filter((id) => values[id] === undefined);
    const total = Math.max(required.length + 2, 2);
    return { percent: Math.round(((total - missing.length) / total) * 100), missing };
  };
  return <Page>
    <PageHeader eyebrow="商品与内容 / 商品中心" title="类目与属性" description="维护标准商品到 Ozon 类目、商品类型和属性契约的映射。页面直接显示必填完成度与真实只读校验结果，缺失项会阻止生成可审核商品包。" />
    <CapabilityImplementationNotice capabilityId="product-hub-036" />
    <WorkflowNavigator current="MAPPING" />
    <Card styles={{ body: { padding: 0 } }}><Table rowKey="id" loading={products.isLoading} dataSource={items} scroll={{ x: 1100 }} columns={[
      { title: "标准商品", width: 330, render: (_, item) => <ProductIdentity product={item} /> },
      { title: "Ozon 类目 / 类型", width: 220, render: (_, item) => { const value = item.platform_mappings.find((entry) => entry.platform === "OZON"); return value ? <><span>{value.category_id}</span><br /><Typography.Text type="secondary">类型 {value.type_id ?? "缺失"}</Typography.Text></> : <Tag color="warning">尚未映射</Tag>; } },
      { title: "必填属性完成度", width: 230, render: (_, item) => <Progress percent={completion(item).percent} status={completion(item).missing.length ? "active" : "success"} /> },
      { title: "缺失项", width: 240, render: (_, item) => completion(item).missing.length ? <Space wrap>{completion(item).missing.map((value) => <Tag color="error" key={value}>{value}</Tag>)}</Space> : <Tag color="success">全部满足</Tag> },
      { title: "规则版本", width: 130, render: (_, item) => item.platform_mappings.find((entry) => entry.platform === "OZON")?.rule_version ?? "—" },
      { title: "操作", fixed: "right", width: 150, render: (_, item) => <Button type="link" onClick={() => setSelected(item)}>编辑属性映射</Button> },
    ]} /></Card>
    <Drawer title={selected ? `Ozon 类目属性 · ${selected.name}` : "Ozon 类目属性"} open={Boolean(selected)} onClose={() => setSelected(null)} size="large">
      {selected ? <Form key={selected.id} form={mappingForm} layout="vertical" initialValues={(() => { const current = selected.platform_mappings.find((item) => item.platform === "OZON"); return { category_selection: current ? `${current.category_id}:${current.type_id ?? ""}` : undefined, category_id: current?.category_id, type_id: current?.type_id, attributes: current?.attributes.values ?? {}, required_attribute_ids: (current?.attributes.required_attribute_ids ?? []).join("\n") }; })()} onFinish={(value) => mapping.mutate(value)}>
        <Alert style={{ marginBottom: 16 }} type="info" showIcon title="真实 Ozon 只读校验" description="保存时读取测试店铺的类目属性契约，不调用商品创建或更新接口。" />
        <Form.Item name="category_selection" label="搜索真实 Ozon 类目或商品类型" rules={[{ required: true, message: "请选择 Ozon 类目与商品类型" }]}>
          <Select
            showSearch
            filterOption={false}
            loading={categoryCandidates.isFetching}
            placeholder="输入俄文类目、商品类型或类目路径关键词"
            onSearch={setCategoryQuery}
            onChange={(value) => {
              const candidate = categoryCandidates.data?.items.find((item) => `${item.category_id}:${item.type_id}` === value);
              if (candidate) mappingForm.setFieldsValue({ category_id: candidate.category_id, type_id: candidate.type_id });
            }}
            options={(categoryCandidates.data?.items ?? []).map((item) => ({
              value: `${item.category_id}:${item.type_id}`,
              label: `${item.path.join(" / ")} · ${item.type_name}`,
            }))}
            notFoundContent={categoryQuery.trim().length < 2 ? "输入至少 2 个字符开始检索" : "未找到匹配类目"}
          />
        </Form.Item>
        <Form.Item name="category_id" hidden><Input /></Form.Item>
        <Form.Item name="type_id" hidden><Input /></Form.Item>
        <Flex gap={12} wrap><Form.Item name="store_reference" label="测试店铺标识"><Input style={{ width: 260 }} placeholder="例如 ozon-test" /></Form.Item></Flex>
        {(selected.platform_mappings.find((item) => item.platform === "OZON")?.attributes.contract ?? []).map((field) => <AttributeFieldRenderer key={String(field.id)} field={field as { id: string; name?: string; is_required?: boolean; is_collection?: boolean }} />)}
        <Form.Item name="required_attribute_ids" label="必填属性契约"><Input.TextArea rows={2} readOnly /></Form.Item><Button type="primary" htmlType="submit" loading={mapping.isPending}>保存并执行只读校验</Button>
      </Form> : null}
    </Drawer>
  </Page>;
}

type QualityRow = { product: MasterProduct; severity: "阻断" | "关注" | "通过"; issues: string[] };
function qualityRows(products: MasterProduct[], packages: ListingPackage[]): QualityRow[] {
  return products.map((product) => {
    const issues: string[] = [];
    if (!product.readiness.has_primary_source) issues.push("缺少主货源");
    if (!product.readiness.mapped_platforms.includes("OZON")) issues.push("缺少 Ozon 类目映射");
    if (!product.pricing_quotes.length) issues.push("SKU 尚未定价");
    if (product.pricing_quotes.some((quote) => quote.gate.passed === false)) issues.push("存在低利润 SKU");
    const productPackages = packages.filter((item) => item.product_id === product.id);
    if (!productPackages.length) issues.push("尚未生成待刊登包");
    if (productPackages.some((item) => item.status === "STALE")) issues.push("存在过期商品包");
    return { product, issues, severity: issues.length > 2 ? "阻断" : issues.length ? "关注" : "通过" };
  });
}

export function ProductQualityPage() {
  const products = useProducts();
  const packages = usePackages();
  const navigate = useNavigate();
  const { organizationSlug, businessSpaceSlug } = useParams();
  const rows = qualityRows(products.data?.items ?? [], packages.data?.items ?? []);
  const go = (suffix: string) => navigate(`/o/${organizationSlug}/w/${businessSpaceSlug}/${suffix}`);
  return <Page>
    <PageHeader eyebrow="商品与内容 / 商品中心" title="商品质检与生命周期" description="这是问题处置队列，不是商品总表。它按货源、属性、成本、内容与商品包状态归并阻断原因，并把处理动作送回对应业务入口。" />
    <CapabilityImplementationNotice capabilityId="product-hub-040" />
    <Flex gap={16} wrap><Card style={{ flex: 1 }}><Statistic title="阻断商品" value={rows.filter((item) => item.severity === "阻断").length} prefix={<ShieldAlert size={18} />} /></Card><Card style={{ flex: 1 }}><Statistic title="需要关注" value={rows.filter((item) => item.severity === "关注").length} /></Card><Card style={{ flex: 1 }}><Statistic title="全部通过" value={rows.filter((item) => item.severity === "通过").length} prefix={<BadgeCheck size={18} />} /></Card></Flex>
    <Card title="质量异常队列" styles={{ body: { padding: 0 } }}><Table rowKey={({ product }) => product.id} loading={products.isLoading || packages.isLoading} dataSource={rows} scroll={{ x: 1280 }} columns={[
      { title: "标准商品", width: 330, render: (_, row) => <ProductIdentity product={row.product} /> },
      { title: "生命周期", width: 130, render: (_, row) => <Tag>{row.product.status}</Tag> },
      { title: "质检结论", width: 110, render: (_, row) => <Tag color={row.severity === "阻断" ? "error" : row.severity === "关注" ? "warning" : "success"}>{row.severity}</Tag> },
      { title: "具体问题", width: 430, render: (_, row) => row.issues.length ? <Space wrap>{row.issues.map((issue) => <Tag key={issue}>{issue}</Tag>)}</Space> : "未发现阻断项" },
      { title: "负责人", width: 130, render: (_, row) => row.product.production_summary.assignee ?? <Tag>待分派</Tag> },
      { title: "版本审计", width: 130, render: (_, row) => `${row.product.revisions.length} 条修订` },
      { title: "处置", fixed: "right", width: 230, render: (_, row) => <Space><Button size="small" onClick={() => go("products/sources")}>货源</Button><Button size="small" onClick={() => go("products/mappings")}>属性</Button><Button size="small" onClick={() => go(row.product.pricing_quotes.length ? "publication/readiness" : "pricing/simulator")}>下一阻断</Button></Space> },
    ]} /></Card>
  </Page>;
}

export function ProfitSimulatorPage() {
  const products = useProducts();
  const refresh = useRefresh();
  const [form] = Form.useForm<Record<string, string>>();
  const [result, setResult] = useState<{ recommended_price: string; calculation: Record<string, unknown>; gate: { passed: boolean; blockers: string[] } } | null>(null);
  const [batchResult, setBatchResult] = useState<{ succeeded: number; failed: number } | null>(null);
  const variants = (products.data?.items ?? []).flatMap((product) => product.variants.map((variant) => ({ product, variant })));
  const payload = (value: Record<string, string>) => ({ platform: "OZON", currency: "RUB", exchange_rate: value.exchange_rate, exchange_fluctuation_rate: value.exchange_fluctuation_rate || "0", platform_fee_rate: value.platform_fee_rate, logistics_cost: value.logistics_cost, logistics_route_id: value.logistics_route_id || undefined, target_margin_rate: value.target_margin_rate, sale_price: value.sale_price || undefined, weight_g: value.weight_g, domestic_shipping_cost: value.domestic_shipping_cost || "0", packaging_cost: value.packaging_cost || "0", label_fee_cny: value.label_fee_cny || "0", other_cost: value.other_cost || "0", minimum_margin_rate: value.minimum_margin_rate, minimum_profit_cny: value.minimum_profit_cny || "0", price_rounding_step: value.price_rounding_step || "1" });
  const quote = useMutation({ mutationFn: (value: Record<string, string>) => createPricingQuote(value.variant_id, payload(value)), onSuccess: async (value) => { setResult(value); await refresh(); } });
  const batchQuote = useMutation({
    mutationFn: async (value: Record<string, string>) => Promise.allSettled(variants.map(({ variant }) => createPricingQuote(variant.id, payload(value)))),
    onSuccess: async (settled) => { setBatchResult({ succeeded: settled.filter((item) => item.status === "fulfilled").length, failed: settled.filter((item) => item.status === "rejected").length }); await refresh(); },
  });
  return <Page>
    <PageHeader eyebrow="刊登与店铺 / 定价与利润" title="利润模拟" description="采用 Ozon 运营定价工具的双门禁逻辑：目标毛利与最低人民币利润取更高售价，并叠加汇率波动、贴标、包装、物流线路与卢布取整。所有策略和最终售价均可人工调整并保留快照。" />
    <CapabilityImplementationNotice capabilityId="pricing-profit-059" />
    <WorkflowNavigator current="PRICING" />
    <Flex gap={18} align="start" wrap>
      <Card title="费率与物流场景（全部可编辑）" style={{ flex: "1 1 560px" }}><Form form={form} layout="vertical" initialValues={{ exchange_rate: "12.5", exchange_fluctuation_rate: "0.03", platform_fee_rate: "0.15", logistics_cost: "300", target_margin_rate: "0.20", minimum_margin_rate: "0.10", minimum_profit_cny: "5", price_rounding_step: "1", weight_g: "350", domestic_shipping_cost: "0", packaging_cost: "0", label_fee_cny: "0", other_cost: "0" }} onFinish={(value) => quote.mutate(value)}>
        <Form.Item name="variant_id" label="标准 SKU" rules={[{ required: true }]}><Select showSearch optionFilterProp="label" options={variants.map(({ product, variant }) => ({ value: variant.id, label: `${product.product_code} / ${variant.sku_code} / ${product.name}` }))} /></Form.Item>
        <Flex gap={10} wrap>{[["weight_g", "实际重量（g）"], ["exchange_rate", "人民币→卢布汇率"], ["exchange_fluctuation_rate", "汇率波动保护率"], ["platform_fee_rate", "平台费率"], ["logistics_cost", "跨境物流（RUB）"], ["domestic_shipping_cost", "国内运费（CNY）"], ["packaging_cost", "包装费（CNY）"], ["label_fee_cny", "贴标费（CNY）"], ["other_cost", "其他成本（CNY）"], ["target_margin_rate", "目标毛利率"], ["minimum_margin_rate", "最低毛利门槛"], ["minimum_profit_cny", "最低利润（CNY）"], ["price_rounding_step", "卢布取整步长"], ["sale_price", "人工指定售价（可空）"]].map(([name, label]) => <Form.Item name={name} label={label} key={name} rules={name === "sale_price" ? [] : [{ required: true }]}><InputNumber stringMode min="0" style={{ width: 180 }} /></Form.Item>)}</Flex>
        <Form.Item name="logistics_route_id" label="物流线路 ID（可选）"><Input placeholder="留空表示使用当前自动线路结果" /></Form.Item>
        <Space wrap><Button type="primary" htmlType="submit" loading={quote.isPending}>计算并保存定价快照</Button><Button loading={batchQuote.isPending} onClick={async () => { const values = await form.validateFields(["weight_g", "exchange_rate", "platform_fee_rate", "logistics_cost", "domestic_shipping_cost", "packaging_cost", "other_cost", "target_margin_rate", "minimum_margin_rate"]); batchQuote.mutate(values); }}>批量试算全部 SKU</Button></Space>
        {batchResult ? <Alert style={{ marginTop: 12 }} type={batchResult.failed ? "warning" : "success"} showIcon title={"批量试算完成：成功 " + batchResult.succeeded + "，失败 " + batchResult.failed} /> : null}
      </Form></Card>
      <Card title="本次试算结果" style={{ flex: "1 1 420px" }}>{result ? <Space orientation="vertical" size={16} style={{ width: "100%" }}><Statistic title="建议售价" value={result.recommended_price} suffix="RUB" prefix={<CircleDollarSign size={18} />} /><Alert type={result.gate.passed ? "success" : "error"} showIcon title={result.gate.passed ? "利润门禁通过" : "低利润，已阻断"} /><Typography.Title level={5}>成本瀑布</Typography.Title><CostWaterfall calculation={result.calculation} currency="RUB" /><Descriptions bordered size="small" column={1} items={[["total_fixed_cost_target", "固定成本合计"], ["margin_rate", "预计毛利率"]].map(([key, label]) => ({ key, label, children: textValue(result.calculation[key]) }))} /></Space> : <Empty description="填写条件后查看成本瀑布" />}</Card>
    </Flex>
  </Page>;
}

export function ProfitGatePage() {
  const products = useProducts();
  const navigate = useNavigate();
  const { organizationSlug, businessSpaceSlug } = useParams();
  const rows = useMemo(() => (products.data?.items ?? []).flatMap((product) => product.pricing_quotes.map((quote) => ({ product, variant: product.variants.find((item) => item.id === quote.variant_id), quote }))), [products.data]);
  const latest = rows.filter((row, index, all) => all.findIndex((candidate) => candidate.quote.variant_id === row.quote.variant_id) === index);
  return <Page>
    <PageHeader eyebrow="刊登与店铺 / 定价与利润" title="价格与利润门禁" description="这里展示每个 SKU 最新一次定价快照的门禁结论，而不是再次提供同一套试算表单。未通过项会明确显示毛利、阈值和阻断代码。" extra={<Button type="primary" onClick={() => navigate(`/o/${organizationSlug}/w/${businessSpaceSlug}/pricing/simulator`)}>新建利润试算</Button>} />
    <CapabilityImplementationNotice capabilityId="pricing-profit-060" />
    <WorkflowNavigator current="PRICING" />
    <Flex gap={16} wrap><Card style={{ flex: 1 }}><Statistic title="已定价 SKU" value={latest.length} /></Card><Card style={{ flex: 1 }}><Statistic title="通过门禁" value={latest.filter((row) => row.quote.gate.passed).length} /></Card><Card style={{ flex: 1 }}><Statistic title="低利润阻断" value={latest.filter((row) => !row.quote.gate.passed).length} /></Card></Flex>
    <Card title="低利润处置队列" styles={{ body: { padding: 0 } }}><Table rowKey={({ quote }) => quote.id} loading={products.isLoading} dataSource={latest} scroll={{ x: 1240 }} locale={{ emptyText: <Empty description="尚无定价快照，请先进入利润模拟" /> }} columns={[
      { title: "商品 / SKU", width: 330, render: (_, row) => <><ProductIdentity product={row.product} /><Typography.Text type="secondary">SKU：{row.variant?.sku_code ?? row.quote.variant_id}</Typography.Text></> },
      { title: "建议售价", width: 140, render: (_, row) => `${row.quote.recommended_price} ${row.quote.currency}` },
      { title: "实际试算售价", width: 140, render: (_, row) => `${textValue(row.quote.calculation.evaluated_sale_price)} ${row.quote.currency}` },
      { title: "毛利率 / 门槛", width: 190, render: (_, row) => `${(numberValue(row.quote.calculation.margin_rate) * 100).toFixed(1)}% / ${(numberValue(row.quote.calculation.minimum_margin_rate) * 100).toFixed(1)}%` },
      { title: "门禁结论", width: 170, render: (_, row) => <Tag color={row.quote.gate.passed ? "success" : "error"}>{row.quote.gate.passed ? "通过" : "LOW_MARGIN_BLOCKED"}</Tag> },
      { title: "快照时间", width: 190, render: (_, row) => new Date(row.quote.created_at).toLocaleString() },
      { title: "操作", fixed: "right", width: 120, render: () => <Button type="link" onClick={() => navigate(`/o/${organizationSlug}/w/${businessSpaceSlug}/pricing/simulator`)}>调整售价</Button> },
    ]} /></Card>
  </Page>;
}

export function ListingReadinessPage() {
  const products = useProducts();
  const packages = usePackages();
  const refresh = useRefresh();
  const [createFor, setCreateFor] = useState<MasterProduct | null>(null);
  const [reviewing, setReviewing] = useState<ListingPackage | null>(null);
  const catalogProductId = createFor?.catalog_product_id ?? "";
  const contentPackages = useQuery({ enabled: Boolean(catalogProductId), queryKey: ["content-packages", catalogProductId], queryFn: ({ signal }) => listContentPackages(catalogProductId, signal) });
  const imagePackages = useQuery({ enabled: Boolean(catalogProductId), queryKey: ["image-packages", catalogProductId], queryFn: ({ signal }) => listImagePackages(catalogProductId, signal) });
  const create = useMutation({
    mutationFn: (value: Record<string, unknown>) => {
      if (!createFor) throw new Error("未选择商品");
      const contentPackage = contentPackages.data?.find((item) => item.id === String(value.content_package_id));
      const content = contentPackage?.payload ?? {};
      const selectedImageIds = Array.isArray(value.image_package_ids) ? value.image_package_ids.map(String) : [];
      return createListingPackage(createFor.id, {
        platform: "OZON",
        title: String(content.title ?? value.title ?? ""),
        description: String(content.description ?? value.description ?? ""),
        bullet_points: Array.isArray(content.bullets) ? content.bullets.map(String) : lines(String(value.bullet_points ?? "")),
        image_urls: selectedImageIds.map((id) => `guangxu-package://${id}`),
        content_provider: contentPackage ? "FROZEN_CONTENT_PACKAGE" : "MANUAL",
        content_package_id: contentPackage?.id,
        image_package_ids: selectedImageIds,
      });
    },
    onSuccess: async (result) => {
      message[result.status === "BLOCKED" ? "warning" : "success"](result.status === "BLOCKED" ? "商品包已保存，但仍被门禁阻断" : "商品包已进入人工审核");
      setCreateFor(null);
      await refresh();
    },
  });
  const action = useMutation({ mutationFn: ({ item, decision }: { item: ListingPackage; decision: "APPROVE" | "REJECT" | "FREEZE" }) => decision === "FREEZE" ? freezeListingPackage(item.id) : reviewListingPackage(item.id, decision, decision === "REJECT" ? "人工审核驳回" : ""), onSuccess: async () => { setReviewing(null); await refresh(); } });
  const items = packages.data?.items ?? [];
  const productById = new Map((products.data?.items ?? []).map((item) => [item.id, item]));
  return <Page>
    <PageHeader eyebrow="刊登与店铺 / 刊登作业" title="刊登准备池" description="这是待刊登商品包队列。审核、驳回、冻结和过期状态都针对不可变商品包版本，不直接修改标准商品，更不会写入 Ozon。" extra={<Button type="primary" disabled={!products.data?.items.length} onClick={() => setCreateFor(products.data?.items[0] ?? null)}>生成待刊登商品包</Button>} />
    <CapabilityImplementationNotice capabilityId="listing-online-products-061" />
    <WorkflowNavigator current="READINESS" />
    <Flex gap={16} wrap><Card style={{ flex: 1 }}><Statistic title="待人工审核" value={items.filter((item) => item.status === "PENDING_REVIEW").length} /></Card><Card style={{ flex: 1 }}><Statistic title="门禁阻断" value={items.filter((item) => item.status === "BLOCKED").length} /></Card><Card style={{ flex: 1 }}><Statistic title="已冻结" value={items.filter((item) => item.status === "FROZEN").length} prefix={<PackageCheck size={18} />} /></Card><Card style={{ flex: 1 }}><Statistic title="已过期" value={items.filter((item) => item.status === "STALE").length} /></Card></Flex>
    <Card styles={{ body: { padding: 0 } }}><Table rowKey="id" loading={packages.isLoading} dataSource={items} scroll={{ x: 1550 }} columns={[
      { title: "标准商品", width: 330, render: (_, item) => { const product = productById.get(item.product_id); return product ? <ProductIdentity product={product} /> : item.product_id; } },
      { title: "商品包标题", width: 250, render: (_, item) => <Typography.Text strong>{textValue(item.payload.title)}</Typography.Text> },
      { title: "状态", width: 140, render: (_, item) => <Tag color={item.status === "FROZEN" ? "success" : item.status === "BLOCKED" || item.status === "STALE" ? "error" : "processing"}>{item.status}</Tag> },
      { title: "门禁 / 过期原因", width: 370, render: (_, item) => { const blockers = listValue(item.validation.blockers); const staleReason = typeof item.validation.stale_reason === "string" ? [item.validation.stale_reason] : []; const reasons = [...blockers, ...staleReason]; return reasons.length ? <Space wrap>{reasons.map((value) => <Tag color={item.status === "STALE" ? "error" : "warning"} key={value}>{labelBlocker(value)}</Tag>)}</Space> : <Tag color="success">无阻断项</Tag>; } },
      { title: "内容资源", width: 180, render: (_, item) => `${listValue(item.payload.bullet_points).length} 卖点 / ${listValue(item.payload.image_urls).length} 图片` },
      { title: "依赖版本快照", width: 280, render: (_, item) => <Space orientation="vertical" size={0}><Typography.Text>商品 v{textValue(item.dependency_snapshot.product_version)}</Typography.Text><Typography.Text type="secondary">类目 {textValue(item.dependency_snapshot.mapping_version)}</Typography.Text><Typography.Text type="secondary">内容 {textValue(item.dependency_snapshot.content_package_id)}</Typography.Text></Space> },
      { title: "冻结摘要", width: 150, render: (_, item) => <Typography.Text code>{item.digest.slice(0, 12)}</Typography.Text> },
      { title: "创建时间", width: 190, render: (_, item) => new Date(item.created_at).toLocaleString() },
      { title: "操作", fixed: "right", width: 230, render: (_, item) => <Space><Button size="small" onClick={() => setReviewing(item)}>查看</Button>{item.status === "PENDING_REVIEW" ? <Button size="small" type="primary" onClick={() => action.mutate({ item, decision: "APPROVE" })}>通过</Button> : null}{item.status === "APPROVED" ? <Button size="small" type="primary" onClick={() => action.mutate({ item, decision: "FREEZE" })}>冻结</Button> : null}</Space> },
    ]} /></Card>
    <Modal title={createFor ? `生成商品包 · ${createFor.name}` : "生成商品包"} open={Boolean(createFor)} onCancel={() => setCreateFor(null)} footer={null} width={720}>{createFor ? <Form key={createFor.id} layout="vertical" initialValues={{ product_id: createFor.id }} onFinish={(value) => create.mutate(value)}><Form.Item label="标准商品" name="product_id"><Select onChange={(id) => setCreateFor(products.data?.items.find((item) => item.id === id) ?? null)} options={(products.data?.items ?? []).map((item) => ({ value: item.id, label: `${item.product_code} / ${item.name}` }))} /></Form.Item>{catalogProductId ? <><Alert style={{ marginBottom: 16 }} type="info" showIcon message="从已审核冻结版本组装" description="标题、卖点、描述和图片只引用不可变内容包与图片包；商品包会保存版本 ID 和摘要，防止人工复制时串品。" /><Form.Item name="content_package_id" label="冻结内容版本" rules={[{ required: true }]}><Select loading={contentPackages.isLoading} options={(contentPackages.data ?? []).map((item) => ({ value: item.id, label: `内容 v${item.content_draft_version} · ${item.digest.slice(0, 10)}` }))} /></Form.Item><Form.Item name="image_package_ids" label="冻结图片版本" rules={[{ required: true, type: "array", min: 1 }]}><Select mode="multiple" loading={imagePackages.isLoading} options={(imagePackages.data ?? []).map((item) => ({ value: item.id, label: `${textValue(item.payload.image_type)} · ${item.digest.slice(0, 10)}` }))} /></Form.Item></> : <><Alert style={{ marginBottom: 16 }} type="warning" showIcon message="自有供应链商品暂未关联内容版本" description="可先人工录入俄语内容；建立事实对象并冻结内容后，应改用版本化装配。" /><Form.Item name="title" label="俄语标题" rules={[{ required: true }]}><Input /></Form.Item><Form.Item name="description" label="俄语描述" rules={[{ required: true }]}><Input.TextArea rows={5} /></Form.Item><Form.Item name="bullet_points" label="卖点（每行一条）"><Input.TextArea rows={3} /></Form.Item></>}<Button type="primary" htmlType="submit" loading={create.isPending}>保存并执行全部门禁</Button></Form> : null}</Modal>
    <Drawer title="商品包审核详情" open={Boolean(reviewing)} onClose={() => setReviewing(null)} size="large">{reviewing ? <Space orientation="vertical" size={16} style={{ width: "100%" }}><Alert type={reviewing.status === "BLOCKED" ? "error" : "info"} showIcon title={`当前状态：${reviewing.status}`} description={listValue(reviewing.validation.blockers).map(labelBlocker).join("、") || "全部生成门禁已通过，可进行人工审核。"} /><Descriptions bordered column={1} items={[{ key: "title", label: "标题", children: textValue(reviewing.payload.title) }, { key: "description", label: "描述", children: textValue(reviewing.payload.description) }, { key: "images", label: "图片", children: listValue(reviewing.payload.image_urls).join("\n") || "—" }, { key: "digest", label: "冻结摘要", children: reviewing.digest }, { key: "write", label: "外部写入", children: <Tag color="success">0 次</Tag> }]} />{reviewing.status === "PENDING_REVIEW" ? <Space><Button type="primary" onClick={() => action.mutate({ item: reviewing, decision: "APPROVE" })}>审核通过</Button><Button danger onClick={() => action.mutate({ item: reviewing, decision: "REJECT" })}>驳回</Button></Space> : null}</Space> : null}</Drawer>
  </Page>;
}

export function ListingDryRunPage() {
  const products = useProducts();
  const packages = usePackages();
  const [selected, setSelected] = useState<ListingPackage | null>(null);
  const [result, setResult] = useState<{ mode: "DRY_RUN"; status: "READY" | "BLOCKED"; field_results: Array<{ field: string; passed: boolean; code: string; severity: string }>; external_write: false; write_endpoint_calls: 0 } | null>(null);
  const dryRun = useMutation({ mutationFn: (value: { store_reference: string }) => { if (!selected) throw new Error("未选择商品包"); return runListingDryRun(selected.id, value.store_reference); }, onSuccess: setResult });
  const items = packages.data?.items ?? [];
  const productById = new Map((products.data?.items ?? []).map((item) => [item.id, item]));
  return <Page>
    <PageHeader eyebrow="刊登与店铺 / 刊登作业" title="刊登校验与 Dry-run" description="选择已经冻结的商品包，预览将要校验的 Ozon 载荷并执行字段级只读校验。结果明确记录外部写接口调用次数，当前必须始终为 0。" />
    <CapabilityImplementationNotice capabilityId="listing-online-products-063" />
    <WorkflowNavigator current="DRY_RUN" />
    <Alert type="success" showIcon icon={<ShieldCheck size={18} />} title="生产写入硬门禁已启用 · Ozon 写接口调用 0 次" description="本入口只允许 Ozon 查询与 dry-run；不会创建、更新、发布或删除任何 Ozon 商品。" />
    <Card size="small" title="字段定位说明"><Typography.Text type="secondary">校验失败会直接标记字段，并指向类目属性、利润模拟或刊登准备池，不要求运营人员从头排查整件商品。</Typography.Text></Card>
    <Flex gap={18} align="start" wrap>
      <Card title="1. 选择冻结商品包" style={{ flex: "1 1 500px" }}><Table size="small" rowKey="id" loading={packages.isLoading || products.isLoading} dataSource={items} pagination={{ pageSize: 6 }} columns={[{ title: "标准商品", width: 280, render: (_, item) => { const product = productById.get(item.product_id); return product ? <ProductIdentity product={product} compact /> : item.product_id; } }, { title: "状态", dataIndex: "status", render: (value) => <Tag color={value === "FROZEN" ? "success" : undefined}>{value}</Tag> }, { title: "操作", render: (_, item) => <Button size="small" disabled={item.status !== "FROZEN"} onClick={() => { setSelected(item); setResult(null); }}>选择</Button> }]} /></Card>
      <Card title="2. 载荷预览与执行" style={{ flex: "1 1 520px" }}>{selected ? <Space orientation="vertical" size={14} style={{ width: "100%" }}><Descriptions size="small" bordered column={1} items={[{ key: "title", label: "标题", children: textValue(selected.payload.title) }, { key: "category", label: "类目 / 类型", children: `${textValue(selected.payload.category_id)} / ${textValue(selected.payload.type_id)}` }, { key: "variants", label: "SKU 数量", children: listValue(selected.payload.variants).length }, { key: "images", label: "图片数量", children: listValue(selected.payload.image_urls).length }]} /><Form layout="inline" onFinish={(value) => dryRun.mutate(value)}><Form.Item name="store_reference" label="测试店铺" rules={[{ required: true }]}><Input style={{ width: 220 }} placeholder="Ozon store reference" /></Form.Item><Button type="primary" htmlType="submit" loading={dryRun.isPending}>运行字段级 Dry-run</Button></Form></Space> : <Empty description="请先选择一个已冻结商品包" />}</Card>
    </Flex>
    {result ? <Card title="3. 字段级校验结果" extra={<Space><Tag color={result.status === "READY" ? "success" : "error"}>{result.status}</Tag><Tag color="success">Ozon 写接口调用 {result.write_endpoint_calls} 次</Tag></Space>}><Table rowKey="field" pagination={false} dataSource={result.field_results} columns={[{ title: "字段", dataIndex: "field" }, { title: "结果", dataIndex: "passed", render: (passed) => <Tag color={passed ? "success" : "error"}>{passed ? "通过" : "失败"}</Tag> }, { title: "代码", dataIndex: "code" }, { title: "级别", dataIndex: "severity" }, { title: "字段定位", render: (_, row) => row.passed ? "无需处理" : row.field.startsWith("attributes") ? "前往类目与属性" : row.field.startsWith("price") ? "前往利润模拟" : "前往刊登准备池" }]} /></Card> : null}
  </Page>;
}
