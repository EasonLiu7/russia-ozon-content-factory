import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Drawer,
  Empty,
  Flex,
  Form,
  Image,
  Input,
  InputNumber,
  Modal,
  Segmented,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  Boxes,
  CircleDollarSign,
  Factory,
  GitCompareArrows,
  PackageCheck,
  ScanSearch,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";

import { CapabilityImplementationNotice } from "@/app-shell/CapabilityImplementationNotice";

import { CommercialProductWorkbench } from "./CommercialProductWorkbench";
import {
  claim1688Product,
  createSelfOwnedBatch,
  listIntakeCandidates,
  listMasterProducts,
  type IntakeCandidate,
  type MasterProduct,
} from "./api";
import { ProductLifecyclePanel } from "./ProductLifecyclePanel";
import { WorkflowNavigator } from "./WorkflowNavigator";

type IntakeMode = "1688" | "SELF_OWNED";
type Props = { focus?: "overview" | "intake" };

export function ProductWorkbenchPage({ focus = "overview" }: Props) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { organizationSlug, workspaceSlug, businessSpaceSlug } = useParams();
  const [search, setSearch] = useSearchParams();
  const [selected, setSelected] = useState<MasterProduct | null>(null);
  const [intakeOpen, setIntakeOpen] = useState(false);
  const [intakeMode, setIntakeMode] = useState<IntakeMode>("1688");
  const [deepLinkApplied, setDeepLinkApplied] = useState(false);
  const [form] = Form.useForm();
  const products = useQuery({
    queryKey: ["merchandising", "master-products"],
    queryFn: ({ signal }) => listMasterProducts(signal),
  });
  const candidates = useQuery({
    queryKey: ["merchandising", "intake-candidates"],
    queryFn: ({ signal }) => listIntakeCandidates(signal),
    enabled: focus === "intake",
  });
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["merchandising", "master-products"] });
    await queryClient.invalidateQueries({ queryKey: ["merchandising", "intake-candidates"] });
    setIntakeOpen(false);
    form.resetFields();
  };
  const claim = useMutation({
    mutationFn: claim1688Product,
    onSuccess: async (product) => {
      message.success("真实 1688 快照已认领为标准商品");
      await refresh();
      const workspace = workspaceSlug ?? businessSpaceSlug;
      navigate(`/o/${organizationSlug}/w/${workspace}/products/master?productId=${product.id}&origin=${search.get("origin") === "selection" ? "selection" : "link"}&panel=overview`);
    },
  });
  const selfOwned = useMutation({
    mutationFn: (value: Record<string, string>) =>
      createSelfOwnedBatch([
        {
          product_code: value.product_code,
          name: value.name,
          purchase_price: value.purchase_price,
          weight_g: value.weight_g,
          supplier_name: value.supplier_name,
          variants: [{ sku_code: value.sku_code, option_values: {} }],
        },
      ]),
    onSuccess: async () => {
      message.success("自有供应链商品已建档");
      await refresh();
    },
  });
  const items = products.data?.items ?? [];
  const ready = items.filter((item) => item.readiness.listing_ready).length;
  const pendingDiffs = items.reduce(
    (total, item) =>
      total +
      item.sources.reduce((count, source) => {
        const differences = source.source_snapshot.differences;
        return count + (Array.isArray(differences) ? differences.length : 0);
      }, 0),
    0,
  );

  const submitIntake = async () => {
    const values = await form.validateFields();
    if (intakeMode === "1688") {
      claim.mutate(values);
    } else {
      selfOwned.mutate(values);
    }
  };
  const intakeFocused = focus === "intake";

  useEffect(() => {
    if (!intakeFocused || deepLinkApplied || !candidates.data?.items.length) return;
    const sourceProductId = search.get("sourceProductId");
    const snapshotId = search.get("snapshotId");
    if (!sourceProductId) return;
    const item = candidates.data.items.find((candidate) => (
      candidate.source_product_id === sourceProductId && (!snapshotId || candidate.snapshot_id === snapshotId)
    ));
    if (!item || item.claimed) return;
    setIntakeMode("1688");
    form.setFieldsValue({
      source_product_id: item.source_product_id,
      snapshot_id: item.snapshot_id,
      name: item.title,
      product_code: `GX-${item.supplier_product_id}`,
    });
    setIntakeOpen(true);
    setDeepLinkApplied(true);
  }, [candidates.data?.items, deepLinkApplied, form, intakeFocused, search]);

  if (!intakeFocused) {
    const selectedProductId = search.get("productId");
    const panel = search.get("panel");
    const initialPanel = (["overview", "sources", "mapping", "pricing", "content", "package"] as const).find((value) => value === panel) ?? "overview";
    const origin = search.get("origin") === "selection" ? "selection" : "link";
    return (
      <>
        <div style={{ padding: "20px clamp(18px, 3vw, 44px) 0" }}>
          <WorkflowNavigator current="EDIT" origin={origin} />
        </div>
        <CommercialProductWorkbench
          products={items}
          loading={products.isLoading}
          total={products.data?.total ?? 0}
          onCreate={() => setIntakeOpen(true)}
          selectedProductId={selectedProductId}
          initialPanel={initialPanel}
          onProductSelectionChange={(productId) => {
            const next = new URLSearchParams(search);
            if (productId) next.set("productId", productId);
            else next.delete("productId");
            if (!productId) next.delete("panel");
            setSearch(next, { replace: true });
          }}
          onChanged={async (productId) => {
            const result = await queryClient.fetchQuery({
              queryKey: ["merchandising", "master-products"],
              queryFn: ({ signal }) => listMasterProducts(signal),
            });
            return result.items.find((item) => item.id === productId) ?? null;
          }}
        />
        <Modal
          title="创建标准商品"
          open={intakeOpen}
          onCancel={() => setIntakeOpen(false)}
          onOk={submitIntake}
          okText="创建"
          confirmLoading={claim.isPending || selfOwned.isPending}
          width={620}
        >
          <Space orientation="vertical" size={16} style={{ width: "100%" }}>
            <Segmented<IntakeMode>
              block
              value={intakeMode}
              onChange={setIntakeMode}
              options={[
                { label: "认领真实 1688 快照", value: "1688", icon: <ScanSearch size={16} /> },
                { label: "自有供应链建档", value: "SELF_OWNED", icon: <Factory size={16} /> },
              ]}
            />
            <Form form={form} layout="vertical">
              {intakeMode === "1688" ? (
                <>
                  <Form.Item name="source_product_id" label="1688 来源商品 ID" rules={[{ required: true }]}><Input /></Form.Item>
                  <Form.Item name="snapshot_id" label="已确认快照 ID" rules={[{ required: true }]}><Input /></Form.Item>
                </>
              ) : (
                <>
                  <Form.Item name="purchase_price" label="采购价（CNY）" rules={[{ required: true }]}><InputNumber stringMode min="0" style={{ width: "100%" }} /></Form.Item>
                  <Form.Item name="weight_g" label="实际重量（g）" rules={[{ required: true }]}><InputNumber stringMode min="1" style={{ width: "100%" }} /></Form.Item>
                  <Form.Item name="supplier_name" label="供应商"><Input /></Form.Item>
                  <Form.Item name="sku_code" label="首个 SKU 编码" rules={[{ required: true }]}><Input /></Form.Item>
                </>
              )}
              <Form.Item name="product_code" label="标准商品编码" rules={[{ required: true }]}><Input /></Form.Item>
              <Form.Item name="name" label="标准商品名称" rules={[{ required: true }]}><Input /></Form.Item>
              <Form.Item name="brand" label="品牌"><Input /></Form.Item>
            </Form>
          </Space>
        </Modal>
      </>
    );
  }
  return (
    <main style={{ padding: "24px clamp(18px, 3vw, 44px)", width: "100%" }}>
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <Flex justify="space-between" align="end" gap={16} wrap>
          <div>
            <Typography.Text type="secondary">商品与内容 / 标准商品中台</Typography.Text>
            <Typography.Title level={2} style={{ margin: "6px 0" }}>
              {intakeFocused ? "商品认领与标准化" : "商品工作台"}
            </Typography.Title>
            <Typography.Paragraph type="secondary" style={{ maxWidth: 860, marginBottom: 0 }}>
              {intakeFocused
                ? "把已确认的真实 1688 快照或自有供应链资料转成标准 SPU/SKU，保留来源与人工决策。"
                : "从真实货源或自有供应链建立平台无关的 SPU/SKU，再完成货源对比、Ozon 类目属性、利润门禁、俄语内容、图片审核与待刊登包冻结。"}
            </Typography.Paragraph>
          </div>
          <Button type="primary" size="large" onClick={() => setIntakeOpen(true)}>
            {intakeFocused ? "认领或创建商品" : "创建标准商品"}
          </Button>
        </Flex>

        <CapabilityImplementationNotice capabilityId={intakeFocused ? "product-hub-033" : "product-hub-032"} />
        <WorkflowNavigator current="CLAIM" origin={search.get("origin") === "selection" ? "selection" : "link"} />

        {intakeFocused ? (
          <Alert
            showIcon
            type="info"
            title="标准商品入口"
            description="认领不会覆盖来源快照；重复认领会被明确拒绝。自有供应链商品按批次创建并保留组织隔离。"
          />
        ) : (
          <Alert
            showIcon
            type="info"
            title="P1-S02 全链路工作区"
            description="这里展示真实业务状态，不使用演示完成率。外部平台仅执行只读校验和 dry-run，不会产生 Ozon 写入。"
          />
        )}

        <Flex gap={16} wrap>
          <Card style={{ minWidth: 210, flex: 1 }}>
            <Statistic title="标准 SPU" value={products.data?.total ?? 0} prefix={<Boxes size={18} />} />
          </Card>
          <Card style={{ minWidth: 210, flex: 1 }}>
            <Statistic
              title="标准 SKU"
              value={items.reduce((total, item) => total + item.variants.length, 0)}
              prefix={<CircleDollarSign size={18} />}
            />
          </Card>
          <Card style={{ minWidth: 210, flex: 1 }}>
            <Statistic title="待处理货源差异" value={pendingDiffs} prefix={<GitCompareArrows size={18} />} />
          </Card>
          <Card style={{ minWidth: 210, flex: 1 }}>
            <Statistic title="冻结待刊登包" value={ready} prefix={<PackageCheck size={18} />} />
          </Card>
        </Flex>

        {intakeFocused ? (
          <Card
            title="已确认 1688 来源候选池"
            extra={<Button onClick={() => { setIntakeMode("SELF_OWNED"); form.resetFields(); setIntakeOpen(true); }}>批量录入自有供应链</Button>}
            styles={{ body: { padding: 0 } }}
          >
            <Table<IntakeCandidate>
              rowKey="snapshot_id"
              loading={candidates.isLoading}
              dataSource={candidates.data?.items ?? []}
              scroll={{ x: 960 }}
              locale={{ emptyText: <Empty description="采集中心尚无已确认的 1688 快照" /> }}
              columns={[
                {
                  title: "1688 来源商品",
                  width: 360,
                  render: (_, item) => (
                    <Flex gap={12} align="center">
                      <Image
                        src={item.thumbnail_url ?? undefined}
                        width={58}
                        height={58}
                        preview={false}
                        alt={`${item.title}商品图`}
                        fallback="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='58' height='58'%3E%3Crect width='100%25' height='100%25' rx='8' fill='%23edf1f5'/%3E%3Ctext x='50%25' y='52%25' dominant-baseline='middle' text-anchor='middle' fill='%23718191' font-size='9'%3E暂无图片%3C/text%3E%3C/svg%3E"
                      />
                      <div><Typography.Text strong>{item.title}</Typography.Text><br /><Typography.Text type="secondary">货号 {item.supplier_product_id}</Typography.Text></div>
                    </Flex>
                  ),
                },
                { title: "快照", width: 250, render: (_, item) => <><span>{item.snapshot_id.slice(0, 12)}…</span><br /><Typography.Text type="secondary">{item.confirmed_at ? new Date(item.confirmed_at).toLocaleString() : "已确认"}</Typography.Text></> },
                { title: "来源 SKU", dataIndex: "sku_count", width: 110 },
                { title: "认领状态", dataIndex: "claimed", width: 120, render: (claimed) => <Tag color={claimed ? "success" : "processing"}>{claimed ? "已认领" : "待认领"}</Tag> },
                {
                  title: "操作",
                  fixed: "right",
                  width: 190,
                  render: (_, item) => item.claimed && item.claimed_master_product_id ? (
                    <Button type="link" size="small" onClick={() => navigate(`../master?productId=${item.claimed_master_product_id}&origin=link&panel=overview`)}>打开智能编辑</Button>
                  ) : (
                    <Button type="primary" size="small" disabled={item.claimed} onClick={() => { setIntakeMode("1688"); form.setFieldsValue({ source_product_id: item.source_product_id, snapshot_id: item.snapshot_id, name: item.title, product_code: `GX-${item.supplier_product_id}` }); setIntakeOpen(true); }}>认领并进入智能编辑</Button>
                  ),
                },
              ]}
            />
          </Card>
        ) : null}

        <Card styles={{ body: { padding: 0 } }}>
          <Table<MasterProduct>
            rowKey="id"
            loading={products.isLoading}
            dataSource={items}
            scroll={{ x: 1120 }}
            pagination={{ pageSize: 20, showSizeChanger: false }}
            locale={{
              emptyText: (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description="尚未创建标准商品，请从真实 1688 快照或自有供应链开始"
                />
              ),
            }}
            columns={[
              {
                title: "标准商品",
                key: "name",
                width: 280,
                render: (_, item) => (
                  <div>
                    <Typography.Text strong>{item.name}</Typography.Text>
                    <br />
                    <Typography.Text type="secondary">
                      {item.product_code} · {item.brand ?? "无品牌"}
                    </Typography.Text>
                  </div>
                ),
              },
              {
                title: "SKU",
                key: "skus",
                width: 220,
                render: (_, item) => (
                  <Space wrap>
                    {item.variants.slice(0, 3).map((variant) => (
                      <Tag key={variant.id}>{variant.sku_code}</Tag>
                    ))}
                    {item.variants.length > 3 ? <Tag>+{item.variants.length - 3}</Tag> : null}
                  </Space>
                ),
              },
              {
                title: "主 / 备货源",
                key: "source",
                width: 210,
                render: (_, item) => {
                  const primary = item.sources.find((source) => source.is_primary);
                  return (
                    <Space orientation="vertical" size={2}>
                      <span>{primary?.supplier_name ?? primary?.external_id ?? "待绑定主货源"}</span>
                      <Typography.Text type="secondary">
                        {Math.max(0, item.sources.length - 1)} 个备用货源
                      </Typography.Text>
                    </Space>
                  );
                },
              },
              {
                title: "平台适配",
                key: "platforms",
                width: 160,
                render: (_, item) => (
                  <Space>
                    {item.readiness.mapped_platforms.length ? (
                      item.readiness.mapped_platforms.map((platform) => (
                        <Tag color="blue" key={platform}>{platform}</Tag>
                      ))
                    ) : (
                      <Tag>未映射</Tag>
                    )}
                  </Space>
                ),
              },
              {
                title: "刊登状态",
                key: "ready",
                width: 160,
                render: (_, item) => (
                  <Tag color={item.readiness.listing_ready ? "success" : "warning"}>
                    {item.readiness.listing_ready ? "已冻结待刊登包" : "仍有门禁未通过"}
                  </Tag>
                ),
              },
              {
                title: "操作",
                key: "action",
                width: 150,
                fixed: "right",
                render: (_, item) => (
                  <Button type="link" onClick={() => setSelected(item)}>
                    进入全链路
                  </Button>
                ),
              },
            ]}
          />
        </Card>
      </Space>

      <Modal
        title="创建标准商品"
        open={intakeOpen}
        onCancel={() => setIntakeOpen(false)}
        onOk={submitIntake}
        okText="创建"
        confirmLoading={claim.isPending || selfOwned.isPending}
        width={620}
      >
        <Space orientation="vertical" size={16} style={{ width: "100%" }}>
          <Segmented<IntakeMode>
            block
            value={intakeMode}
            onChange={setIntakeMode}
            options={[
              { label: "认领真实 1688 快照", value: "1688", icon: <ScanSearch size={16} /> },
              { label: "自有供应链建档", value: "SELF_OWNED", icon: <Factory size={16} /> },
            ]}
          />
          <Form form={form} layout="vertical">
            {intakeMode === "1688" ? (
              <>
                <Form.Item name="source_product_id" label="1688 来源商品 ID" rules={[{ required: true }]}>
                  <Input placeholder="来自采集与清洗中心的来源商品 ID" />
                </Form.Item>
                <Form.Item name="snapshot_id" label="已确认快照 ID" rules={[{ required: true }]}>
                  <Input placeholder="只允许认领已确认且属于当前组织的快照" />
                </Form.Item>
              </>
            ) : (
              <>
                <Form.Item name="purchase_price" label="采购价（CNY）" rules={[{ required: true }]}>
                  <InputNumber stringMode min="0" style={{ width: "100%" }} />
                </Form.Item>
                <Form.Item name="weight_g" label="实际重量（g）" rules={[{ required: true }]}>
                  <InputNumber stringMode min="1" style={{ width: "100%" }} />
                </Form.Item>
                <Form.Item name="supplier_name" label="供应商">
                  <Input />
                </Form.Item>
                <Form.Item name="sku_code" label="首个 SKU 编码" rules={[{ required: true }]}>
                  <Input />
                </Form.Item>
              </>
            )}
            <Form.Item name="product_code" label="标准商品编码" rules={[{ required: true }]}>
              <Input />
            </Form.Item>
            <Form.Item name="name" label="标准商品名称" rules={[{ required: true }]}>
              <Input />
            </Form.Item>
            <Form.Item name="brand" label="品牌">
              <Input />
            </Form.Item>
          </Form>
        </Space>
      </Modal>

      <Drawer
        title={selected?.name}
        size="large"
        open={selected !== null}
        onClose={() => setSelected(null)}
      >
        {selected ? (
          <ProductLifecyclePanel
            product={selected}
            onChanged={async () => {
              const result = await queryClient.fetchQuery({
                queryKey: ["merchandising", "master-products"],
                queryFn: ({ signal }) => listMasterProducts(signal),
              });
              setSelected(
                result.items.find((item) => item.id === selected.id) ?? null,
              );
            }}
          />
        ) : null}
      </Drawer>
    </main>
  );
}
