import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Col,
  Empty,
  Flex,
  Form,
  Image,
  Input,
  InputNumber,
  List,
  Modal,
  Progress,
  Row,
  Segmented,
  Select,
  Space,
  Statistic,
  Tag,
  Typography,
  message,
} from "antd";
import { ArrowRight, Database, Play, Plus, SlidersHorizontal, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";

import { WorkflowNavigator } from "@/features/merchandising/WorkflowNavigator";

import {
  claimSelectionResult,
  createSelectionProject,
  createSelectionRun,
  listSelectionProjects,
  listSelectionResults,
  listSelectionRuns,
  updateSelectionProject,
  type SelectionClassification,
  type SelectionProject,
  type SelectionProjectInput,
  type SelectionResult,
} from "./api";

const { Paragraph, Text, Title } = Typography;

const selectionPresets = [
  "类目机会",
  "关键词需求",
  "热销复制与差异化",
  "价格带空缺",
  "新品与趋势",
  "差评痛点",
  "低竞争高需求",
  "利润反推",
  "物流友好型",
  "供应商稳定性",
  "跨平台价差",
  "店铺经营数据扩品",
];

const classificationMeta: Record<SelectionClassification, { label: string; color: string }> = {
  RECOMMENDED: { label: "推荐", color: "success" },
  WATCH: { label: "观察", color: "warning" },
  ELIMINATED: { label: "淘汰", color: "default" },
};

type ProjectFormValues = {
  name: string;
  presets: string[];
  category?: string;
  minimum_price?: number;
  maximum_price?: number;
  minimum_margin_rate?: number;
  enabled_gates?: string[];
};

function projectInput(values: ProjectFormValues): SelectionProjectInput {
  return {
    name: values.name,
    target_market: "RU",
    target_platform: "OZON",
    presets: values.presets,
    conditions: {
      category: values.category || null,
      minimum_price: values.minimum_price ?? null,
      maximum_price: values.maximum_price ?? null,
    },
    gates: {
      enabled: values.enabled_gates ?? [],
      minimum_margin_rate: values.minimum_margin_rate == null ? null : values.minimum_margin_rate / 100,
    },
  };
}

function numericValue(value: unknown): number | undefined {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() && Number.isFinite(Number(value))) return Number(value);
  return undefined;
}

function projectFormValues(project: SelectionProject): ProjectFormValues {
  const enabled = project.gates.enabled;
  const marginRate = numericValue(project.gates.minimum_margin_rate);
  return {
    name: project.name,
    presets: project.presets,
    category: typeof project.conditions.category === "string" ? project.conditions.category : undefined,
    minimum_price: numericValue(project.conditions.minimum_price),
    maximum_price: numericValue(project.conditions.maximum_price),
    minimum_margin_rate: marginRate == null ? undefined : marginRate * 100,
    enabled_gates: Array.isArray(enabled) ? enabled.filter((item): item is string => typeof item === "string") : [],
  };
}

export function SelectionWorkbenchPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { organizationSlug, workspaceSlug } = useParams();
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [classification, setClassification] = useState<"ALL" | SelectionClassification>("ALL");
  const [projectModalOpen, setProjectModalOpen] = useState(false);
  const [editingProject, setEditingProject] = useState<SelectionProject | null>(null);
  const [form] = Form.useForm<ProjectFormValues>();

  const projects = useQuery({ queryKey: ["selection", "projects"], queryFn: ({ signal }) => listSelectionProjects(signal) });
  const projectItems = projects.data?.items ?? [];
  const activeProjectId = selectedProjectId ?? projectItems[0]?.id ?? null;
  const activeProject = projectItems.find((item) => item.id === activeProjectId) ?? null;
  const runs = useQuery({
    queryKey: ["selection", "runs", activeProjectId],
    queryFn: ({ signal }) => listSelectionRuns(activeProjectId ?? undefined, signal),
    enabled: Boolean(activeProjectId),
  });
  const runItems = runs.data?.items ?? [];
  const activeRunId = selectedRunId ?? runItems[0]?.id ?? null;
  const activeRun = runItems.find((item) => item.id === activeRunId) ?? null;
  const results = useQuery({
    queryKey: ["selection", "results", activeRunId],
    queryFn: ({ signal }) => listSelectionResults(activeRunId as string, signal),
    enabled: Boolean(activeRunId),
  });
  const visibleResults = useMemo(
    () => (results.data?.items ?? []).filter((item) => classification === "ALL" || item.classification === classification),
    [classification, results.data?.items],
  );

  const saveProject = useMutation({
    mutationFn: (values: ProjectFormValues) => editingProject
      ? updateSelectionProject(editingProject.id, { ...projectInput(values), expected_row_version: editingProject.row_version })
      : createSelectionProject(projectInput(values)),
    onSuccess: async (created) => {
      message.success(editingProject ? "选品项目已更新；后续运行会冻结新版本条件" : "选品项目已保存，可在以后复用");
      setSelectedProjectId(created.id);
      setProjectModalOpen(false);
      setEditingProject(null);
      form.resetFields();
      await queryClient.invalidateQueries({ queryKey: ["selection", "projects"] });
    },
  });
  const openCreateProject = () => {
    setEditingProject(null);
    form.setFieldsValue({
      name: "",
      presets: ["利润反推", "物流友好型"],
      category: undefined,
      minimum_price: undefined,
      maximum_price: undefined,
      enabled_gates: ["MARGIN", "WEIGHT"],
      minimum_margin_rate: 20,
    });
    setProjectModalOpen(true);
  };
  const openEditProject = () => {
    if (!activeProject) return;
    setEditingProject(activeProject);
    form.setFieldsValue(projectFormValues(activeProject));
    setProjectModalOpen(true);
  };
  const runProject = useMutation({
    mutationFn: (projectId: string) => createSelectionRun(projectId),
    onSuccess: async (created) => {
      setSelectedRunId(created.id);
      message.success(created.total_count ? "选品运行完成，结果已进入版本化结果池" : "运行完成；当前真实数据范围内没有命中商品");
      await queryClient.invalidateQueries({ queryKey: ["selection", "runs", activeProjectId] });
      await queryClient.invalidateQueries({ queryKey: ["selection", "results", created.id] });
    },
  });
  const claim = useMutation({
    mutationFn: (item: SelectionResult) => claimSelectionResult(item.id, {
      product_code: `GX-SEL-${item.id.slice(0, 8).toUpperCase()}`,
      name: item.title,
      expected_row_version: item.row_version,
    }),
    onSuccess: (claimed) => {
      message.success(claimed.replayed ? "该商品已认领，正在打开原商品" : "已认领为标准商品，进入智能编辑");
      navigate(`/o/${organizationSlug}/w/${workspaceSlug}/products/master?productId=${claimed.master_product.id}&origin=selection&panel=overview`);
    },
  });

  return (
    <main className="gx-selection-page">
      <Space orientation="vertical" size={20} style={{ width: "100%" }}>
        <Flex justify="space-between" align="end" gap={16} wrap>
          <div>
            <Text type="secondary">选品与货源 / 市场与选品</Text>
            <Title level={2} style={{ margin: "6px 0" }}>选品项目与结果池</Title>
            <Paragraph type="secondary" style={{ maxWidth: 920, marginBottom: 0 }}>
              保存可复用选品条件，运行后先查看版本化结果，再把确认商品一键认领到统一智能编辑器；市场范围、证据覆盖和缺失数据始终可见。
            </Paragraph>
          </div>
          <Button type="primary" size="large" icon={<Plus size={17} />} onClick={openCreateProject}>新建选品项目</Button>
        </Flex>

        <WorkflowNavigator current="DISCOVERY" origin="selection" />

        <Alert
          type="info"
          showIcon
          title="当前真实覆盖"
          description={activeRun ? (
            <Space orientation="vertical" size={2}>
              {activeRun.coverage.datasets.map((item) => <Text key={item}><Database size={14} style={{ verticalAlign: -2 }} /> {item}</Text>)}
              {activeRun.coverage.notes.map((item) => <Text type="secondary" key={item}>{item}</Text>)}
              <Text strong>全程未调用平台写入接口</Text>
            </Space>
          ) : "运行时只读取当前系统已经获授权并落库的数据；不会用静态样例冒充全市场结果。"}
        />

        <Row gutter={[16, 16]}>
          <Col xs={24} xl={7}>
            <Card title="可复用选品项目" extra={<Tag>{projectItems.length} 个</Tag>}>
              <List
                loading={projects.isLoading}
                dataSource={projectItems}
                locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="先创建一个选品项目" /> }}
                renderItem={(item: SelectionProject) => (
                  <List.Item
                    className={item.id === activeProjectId ? "gx-selection-project is-active" : "gx-selection-project"}
                    onClick={() => { setSelectedProjectId(item.id); setSelectedRunId(null); }}
                  >
                    <List.Item.Meta
                      title={<Space wrap><Text strong>{item.name}</Text><Tag>{item.target_market} / {item.target_platform}</Tag></Space>}
                      description={<Space wrap>{item.presets.slice(0, 3).map((preset) => <Tag key={preset}>{preset}</Tag>)}</Space>}
                    />
                  </List.Item>
                )}
              />
            </Card>
          </Col>
          <Col xs={24} xl={17}>
            <Card
              title={<Space><SlidersHorizontal size={18} />选品器</Space>}
              extra={(
                <Space>
                  <Button disabled={!activeProject} onClick={openEditProject}>编辑当前项目</Button>
                  <Button type="primary" icon={<Play size={16} />} disabled={!activeProject} loading={runProject.isPending} onClick={() => activeProject && runProject.mutate(activeProject.id)}>按当前版本运行</Button>
                </Space>
              )}
            >
              {activeProject ? (
                <Space orientation="vertical" size={14} style={{ width: "100%" }}>
                  <Flex gap={8} wrap>{activeProject.presets.map((preset) => <Tag color="processing" key={preset}>{preset}</Tag>)}</Flex>
                  <Text type="secondary">条件与门禁由用户保存并版本化；不支持的数据指标会在运行覆盖中明确说明，不会自动补假值。</Text>
                  <Flex gap={8} wrap>{runItems.map((item) => <Button key={item.id} type={item.id === activeRunId ? "primary" : "default"} onClick={() => setSelectedRunId(item.id)}>版本 {item.project_version} · {new Date(item.created_at).toLocaleString()}</Button>)}</Flex>
                </Space>
              ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="选择或创建项目后开始选品" />}
            </Card>
          </Col>
        </Row>

        {activeRun ? (
          <Flex gap={16} wrap>
            <Card style={{ minWidth: 180, flex: 1 }}><Statistic title="本次结果" value={activeRun.total_count} /></Card>
            <Card style={{ minWidth: 180, flex: 1 }}><Statistic title="推荐" value={activeRun.recommended_count} valueStyle={{ color: "#16845b" }} /></Card>
            <Card style={{ minWidth: 180, flex: 1 }}><Statistic title="观察" value={activeRun.watch_count} valueStyle={{ color: "#c27803" }} /></Card>
            <Card style={{ minWidth: 180, flex: 1 }}><Statistic title="淘汰" value={activeRun.eliminated_count} /></Card>
          </Flex>
        ) : null}

        <Card
          title={<Space><Sparkles size={18} />选品结果池</Space>}
          extra={<Segmented value={classification} onChange={(value) => setClassification(value as typeof classification)} options={[{ label: "全部", value: "ALL" }, { label: "推荐", value: "RECOMMENDED" }, { label: "观察", value: "WATCH" }, { label: "淘汰", value: "ELIMINATED" }]} />}
        >
          <List
            loading={results.isLoading}
            dataSource={visibleResults}
            locale={{ emptyText: <Empty description={activeRun ? "当前分类没有商品结果" : "运行选品项目后，具体商品会进入这里"} /> }}
            renderItem={(item) => <SelectionResultRow item={item} claiming={claim.isPending} onClaim={() => claim.mutate(item)} />}
          />
        </Card>
      </Space>

      <Modal
        title={editingProject ? "编辑可复用选品项目" : "新建可复用选品项目"}
        width={760}
        open={projectModalOpen}
        onCancel={() => { setProjectModalOpen(false); setEditingProject(null); form.resetFields(); }}
        onOk={() => form.validateFields().then((values) => saveProject.mutate(values))}
        confirmLoading={saveProject.isPending}
        okText={editingProject ? "保存修改" : "保存项目"}
      >
        <Form<ProjectFormValues> form={form} layout="vertical" initialValues={{ presets: ["利润反推", "物流友好型"], enabled_gates: ["MARGIN", "WEIGHT"], minimum_margin_rate: 20 }}>
          <Form.Item name="name" label="项目名称" rules={[{ required: true }]}><Input placeholder="例如：俄罗斯收纳用品机会" /></Form.Item>
          <Form.Item name="presets" label="选品方法（可多选）" rules={[{ required: true }]}><Checkbox.Group options={selectionPresets} /></Form.Item>
          <Flex gap={12} wrap>
            <Form.Item name="category" label="类目或关键词"><Input style={{ width: 220 }} /></Form.Item>
            <Form.Item name="minimum_price" label="最低采购价（CNY）"><InputNumber min={0} /></Form.Item>
            <Form.Item name="maximum_price" label="最高采购价（CNY）"><InputNumber min={0} /></Form.Item>
            <Form.Item name="minimum_margin_rate" label="最低目标毛利（%）"><InputNumber min={0} max={100} /></Form.Item>
          </Flex>
          <Form.Item name="enabled_gates" label="由用户启用的硬门禁">
            <Select mode="multiple" options={[{ value: "MARGIN", label: "利润门禁" }, { value: "WEIGHT", label: "重量门禁" }, { value: "SOURCE_DATA", label: "货源信息完整度" }, { value: "COMPLIANCE", label: "合规风险" }]} />
          </Form.Item>
        </Form>
      </Modal>
    </main>
  );
}

function SelectionResultRow({ item, claiming, onClaim }: { item: SelectionResult; claiming: boolean; onClaim: () => void }) {
  const meta = classificationMeta[item.classification];
  const evidence = Object.entries(item.evidence).slice(0, 4);
  return (
    <List.Item
      className="gx-selection-result"
      actions={[
        item.claimed_master_product_id
          ? <Tag color="blue" key="claimed">已进入商品库</Tag>
          : <Button key="claim" type="primary" icon={<ArrowRight size={15} />} iconPlacement="end" loading={claiming} onClick={onClaim}>认领并进入智能编辑</Button>,
      ]}
    >
      <Image
        className="gx-selection-result__image"
        src={item.thumbnail_url ?? undefined}
        fallback="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='96' height='96'%3E%3Crect width='100%25' height='100%25' fill='%23edf1f5'/%3E%3Ctext x='50%25' y='52%25' dominant-baseline='middle' text-anchor='middle' fill='%23718191' font-size='12'%3E暂无图片%3C/text%3E%3C/svg%3E"
        alt={`${item.title}商品图`}
        width={84}
        height={84}
        preview={false}
      />
      <List.Item.Meta
        title={<Space wrap><Text strong>{item.title}</Text><Tag color={meta.color}>{meta.label}</Tag><Tag color="blue">{item.score} 分</Tag></Space>}
        description={(
          <Space orientation="vertical" size={4}>
            <Text type="secondary">{item.supplier_name ?? "供应商待识别"} · {item.purchase_price ? `${item.purchase_price} CNY` : "价格待补采"}</Text>
            <Flex gap={6} wrap>{evidence.map(([key, value]) => <Tag key={key}>{key}：{String(value)}</Tag>)}</Flex>
            <Text type="secondary">临时保留至 {new Date(item.retention_until).toLocaleDateString()}；认领后不再自动清理</Text>
          </Space>
        )}
      />
      <Progress type="circle" percent={item.score} size={54} format={(value) => `${value}`} />
    </List.Item>
  );
}
