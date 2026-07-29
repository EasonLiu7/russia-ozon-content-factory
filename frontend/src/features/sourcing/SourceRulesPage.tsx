import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";

import { ApiError } from "@/shared/api/errors";
import {
  createRule,
  listRules,
  listRuns,
  startRule,
  toggleRule,
  type CollectionRule,
  type CollectionRun,
} from "./ruleApi";

const { Paragraph, Text, Title } = Typography;
const rulesKey = ["source-collection-rules"] as const;
const runsKey = ["source-collection-runs"] as const;

type RuleForm = {
  name: string;
  categoryIds: string;
  minPrice?: number;
  maxPrice?: number;
  minSales?: number;
  listedWithinDays?: number;
  origins?: string;
  maxMoq?: number;
  minSupplierYears?: number;
  maxLeadTimeDays?: number;
  maxItems: number;
};

export function SourceRulesPage() {
  const client = useQueryClient();
  const [form] = Form.useForm<RuleForm>();
  const [feedback, setFeedback] = useState<string | null>(null);
  const rules = useQuery({ queryKey: rulesKey, queryFn: ({ signal }) => listRules(signal) });
  const runs = useQuery({ queryKey: runsKey, queryFn: ({ signal }) => listRuns(signal) });
  const refresh = async () => {
    await Promise.all([
      client.invalidateQueries({ queryKey: rulesKey }),
      client.invalidateQueries({ queryKey: runsKey }),
    ]);
  };
  const create = useMutation({
    mutationFn: (value: RuleForm) =>
      createRule({
        name: value.name,
        conditions: {
          category_ids: split(value.categoryIds),
          min_price: value.minPrice,
          max_price: value.maxPrice,
          min_sales: value.minSales,
          listed_within_days: value.listedWithinDays,
          origins: split(value.origins ?? ""),
          max_moq: value.maxMoq,
          min_supplier_years: value.minSupplierYears,
          max_lead_time_days: value.maxLeadTimeDays,
          max_items: value.maxItems,
        },
      }),
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: async () => {
      form.resetFields();
      setFeedback("采集策略已保存，可交给本地授权执行器运行");
      await refresh();
    },
  });
  const toggle = useMutation({
    mutationFn: toggleRule,
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: refresh,
  });
  const run = useMutation({
    mutationFn: startRule,
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: async () => {
      setFeedback("运行任务已创建，等待本地授权执行器");
      await refresh();
    },
  });
  const columns: ColumnsType<CollectionRule> = [
    {
      title: "策略",
      render: (_, value) => (
        <Space direction="vertical" size={0}>
          <Text strong>{value.name}</Text>
          <Text type="secondary">版本 {value.version}</Text>
        </Space>
      ),
    },
    {
      title: "类目",
      render: (_, value) => String(value.conditions.category_ids ?? "—"),
    },
    {
      title: "上限",
      render: (_, value) => `${String(value.conditions.max_items)} 个商品`,
    },
    {
      title: "启用",
      render: (_, value) => (
        <Switch checked={value.enabled} onChange={() => toggle.mutate(value)} />
      ),
    },
    {
      title: "操作",
      render: (_, value) => (
        <Button disabled={!value.enabled} onClick={() => run.mutate(value)}>
          创建运行任务
        </Button>
      ),
    },
  ];
  const runColumns: ColumnsType<CollectionRun> = [
    { title: "运行 ID", dataIndex: "id", render: (value: string) => value.slice(0, 8) },
    { title: "策略版本", dataIndex: "rule_version" },
    { title: "采集上限", dataIndex: "max_items" },
    {
      title: "状态",
      dataIndex: "status",
      render: (value: string) => <Tag color="processing">{value === "WAITING_EXECUTOR" ? "等待本地执行器" : value}</Tag>,
    },
  ];

  return (
    <main style={{ padding: 24, width: "100%" }}>
      <Space direction="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Text type="secondary">选品与货源 / 自动采集</Text>
          <Title level={2} style={{ margin: "6px 0" }}>智能采集策略</Title>
          <Paragraph type="secondary">按真实选品条件持续发现候选货源，并保留策略版本和运行记录。</Paragraph>
        </div>
        <Alert showIcon type="info" message="安全执行边界" description="策略保存在云端；1688 登录态、验证码与实际浏览动作只在用户授权的本地执行器中发生。每次运行都有最大商品数限制，可随时暂停策略。" />
        {feedback ? <Alert closable showIcon message={feedback} onClose={() => setFeedback(null)} /> : null}
        <Card title="新建采集策略">
          <Form form={form} layout="vertical" initialValues={{ maxItems: 100 }} onFinish={(value) => create.mutate(value)}>
            <Form.Item name="name" label="策略名称" rules={[{ required: true }]}><Input /></Form.Item>
            <Form.Item name="categoryIds" label="1688 类目 ID（逗号分隔）" rules={[{ required: true }]}><Input /></Form.Item>
            <Space wrap align="start">
              <Form.Item name="minPrice" label="最低价"><InputNumber min={0} /></Form.Item>
              <Form.Item name="maxPrice" label="最高价"><InputNumber min={0} /></Form.Item>
              <Form.Item name="minSales" label="最低销量"><InputNumber min={0} /></Form.Item>
              <Form.Item name="listedWithinDays" label="上架天数内"><InputNumber min={0} /></Form.Item>
              <Form.Item name="maxMoq" label="最大起订量"><InputNumber min={0} /></Form.Item>
              <Form.Item name="minSupplierYears" label="供应商最低年限"><InputNumber min={0} /></Form.Item>
              <Form.Item name="maxLeadTimeDays" label="最大发货天数"><InputNumber min={0} /></Form.Item>
              <Form.Item name="maxItems" label="单次商品上限" rules={[{ required: true }]}><InputNumber min={1} max={500} /></Form.Item>
            </Space>
            <Form.Item name="origins" label="发货地（逗号分隔）"><Input placeholder="浙江,广东" /></Form.Item>
            <Button type="primary" htmlType="submit" loading={create.isPending}>保存策略</Button>
          </Form>
        </Card>
        <Card title="策略列表"><Table rowKey="id" columns={columns} dataSource={rules.data ?? []} loading={rules.isLoading} /></Card>
        <Card title="运行记录"><Table rowKey="id" columns={runColumns} dataSource={runs.data ?? []} loading={runs.isLoading} /></Card>
      </Space>
    </main>
  );
}

const split = (value: string) => value.split(/[,，\n]/).map((item) => item.trim()).filter(Boolean);
const safeError = (error: unknown) => error instanceof ApiError ? error.message : "采集策略服务暂时不可用";

