import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";

import { ApiError } from "@/shared/api/errors";

import {
  createProductFact,
  decideProductFact,
  freezeProductFactPackage,
  getProductFacts,
  resolveProductFactConflict,
} from "./api";
import type { CreateFactInput, ProductFact } from "./types";


const { Paragraph, Text, Title } = Typography;

const statusLabel = {
  PENDING: "待确认",
  CONFIRMED: "已确认",
  REJECTED: "已驳回",
} as const;

const statusColor = {
  PENDING: "gold",
  CONFIRMED: "green",
  REJECTED: "default",
} as const;

type FactWorkbenchPageProps = { productId?: string };

export function FactWorkbenchPage({
  productId: providedProductId,
}: FactWorkbenchPageProps) {
  const params = useParams<{ productId: string }>();
  const productId = providedProductId ?? params.productId ?? "";
  const client = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [conflictAnchor, setConflictAnchor] = useState<ProductFact | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [form] = Form.useForm<CreateFactInput>();
  const queryKey = ["product-facts", productId] as const;
  const query = useQuery({
    enabled: Boolean(productId),
    queryFn: ({ signal }) => getProductFacts(productId, signal),
    queryKey,
  });
  const conflictingIds = useMemo(
    () => new Set(query.data?.conflicting_fact_ids ?? []),
    [query.data?.conflicting_fact_ids],
  );
  const conflictGroup = useMemo(() => {
    if (!conflictAnchor) return [];
    return (query.data?.facts ?? []).filter(
      (item) =>
        conflictingIds.has(item.id) &&
        item.fact_key === conflictAnchor.fact_key &&
        item.sku_id === conflictAnchor.sku_id &&
        item.unit === conflictAnchor.unit,
    );
  }, [conflictAnchor, conflictingIds, query.data?.facts]);

  const refresh = () => client.invalidateQueries({ queryKey });
  const decision = useMutation({
    mutationFn: (input: {
      action: "CONFIRM" | "REJECT";
      fact: ProductFact;
    }) =>
      decideProductFact({
        action: input.action,
        expectedVersion: input.fact.row_version,
        factId: input.fact.id,
        productId,
        reason:
          input.action === "CONFIRM"
            ? "人工确认来源证据"
            : "人工驳回来源证据",
      }),
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: () => {
      setFeedback("事实状态已更新");
      void refresh();
    },
  });
  const create = useMutation({
    mutationFn: (input: CreateFactInput) =>
      createProductFact(productId, {
        ...input,
        normalized_value: input.normalized_value || input.value.trim().toLocaleLowerCase(),
        unit: input.unit || null,
        sku_id: input.scope === "SKU" ? input.sku_id : null,
      }),
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: () => {
      setCreateOpen(false);
      form.resetFields();
      setFeedback("事实已添加，等待确认");
      void refresh();
    },
  });
  const resolve = useMutation({
    mutationFn: (chosen: ProductFact) =>
      resolveProductFactConflict({
        chosen,
        competing: conflictGroup.filter((item) => item.id !== chosen.id),
        productId,
      }),
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: () => {
      setConflictAnchor(null);
      setFeedback("冲突已裁决");
      void refresh();
    },
  });
  const freeze = useMutation({
    mutationFn: () => freezeProductFactPackage(productId),
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: (result) =>
      setFeedback(`事实包 v${result.version} 已冻结（${result.fact_count} 条事实）`),
  });

  const columns: ColumnsType<ProductFact> = [
    {
      title: "事实",
      dataIndex: "fact_key",
      key: "fact",
      render: (_, item) => (
        <Space orientation="vertical" size={2}>
          <Space wrap>
            <Text strong>{item.fact_key}</Text>
            {item.high_risk ? <Tag color="red">高风险</Tag> : null}
            {conflictingIds.has(item.id) ? <Tag color="volcano">冲突</Tag> : null}
          </Space>
          <Text>{item.value}{item.unit ? ` ${item.unit}` : ""}</Text>
          <Text type="secondary">
            {item.scope === "SKU" ? `SKU ${item.sku_id}` : "商品级"}
          </Text>
        </Space>
      ),
      width: 260,
    },
    {
      title: "来源证据",
      dataIndex: "source_ref",
      key: "source",
      render: (_, item) => (
        <Space orientation="vertical" size={2}>
          <Text>{item.source_ref}</Text>
          <Text type="secondary">
            {item.source_kind} · 置信度 {Math.round(item.confidence * 100)}%
          </Text>
        </Space>
      ),
    },
    {
      title: "状态",
      dataIndex: "status",
      key: "status",
      render: (value: ProductFact["status"]) => (
        <Tag color={statusColor[value]}>{statusLabel[value]}</Tag>
      ),
      width: 110,
    },
    {
      title: "操作",
      key: "actions",
      render: (_, item) => (
        <Space wrap>
          {item.status === "PENDING" ? (
            <>
              <Button
                size="small"
                loading={decision.isPending}
                onClick={() => decision.mutate({ action: "CONFIRM", fact: item })}
              >
                确认事实
              </Button>
              <Button
                size="small"
                onClick={() => decision.mutate({ action: "REJECT", fact: item })}
              >
                驳回
              </Button>
            </>
          ) : null}
          {conflictingIds.has(item.id) ? (
            <Button size="small" type="primary" onClick={() => setConflictAnchor(item)}>
              裁决冲突
            </Button>
          ) : null}
        </Space>
      ),
      width: 190,
    },
  ];

  if (query.isError) {
    return (
      <Alert
        action={<Button onClick={() => void query.refetch()}>重新加载</Button>}
        showIcon
        title={safeError(query.error)}
        type="error"
      />
    );
  }

  const summary = query.data?.summary;
  const freezeBlocked =
    !summary ||
    summary.confirmed === 0 ||
    summary.conflicts > 0 ||
    (query.data?.facts.some(
      (item) => item.high_risk && item.status === "PENDING",
    ) ?? false);

  return (
    <main className="gx-workbench-page">
      <header className="gx-page-heading">
        <div>
          <Text className="gx-eyebrow">商品治理 · 证据优先</Text>
          <Title level={2}>商品事实证据</Title>
          <Paragraph type="secondary">
            统一管理商品与 SKU 事实、来源位置、置信度和冲突裁决。冻结内容只能引用已确认事实。
          </Paragraph>
        </div>
        <Space wrap>
          <Button onClick={() => setCreateOpen(true)}>添加事实</Button>
          <Button
            disabled={freezeBlocked}
            loading={freeze.isPending}
            onClick={() => freeze.mutate()}
            type="primary"
          >
            冻结事实包
          </Button>
        </Space>
      </header>

      {feedback ? (
        <Alert closable onClose={() => setFeedback(null)} showIcon title={feedback} />
      ) : null}
      {summary?.conflicts ? (
        <Alert
          showIcon
          title={`存在 ${summary.conflicts} 条冲突事实，冻结前必须完成裁决。`}
          type="warning"
        />
      ) : null}

      <section className="gx-stat-grid" aria-label="事实统计">
        <Card><Statistic title="事实总数" value={summary?.total ?? 0} /></Card>
        <Card><Statistic title="待确认" value={summary?.pending ?? 0} /></Card>
        <Card><Statistic title="已确认" value={summary?.confirmed ?? 0} /></Card>
        <Card><Statistic title="冲突" value={summary?.conflicts ?? 0} /></Card>
      </section>

      <Card className="gx-data-card" styles={{ body: { padding: 0 } }}>
        <Table
          columns={columns}
          dataSource={query.data?.facts ?? []}
          loading={query.isLoading}
          locale={{ emptyText: "暂无商品事实，请从来源快照提取或人工添加" }}
          pagination={{ pageSize: 20, showSizeChanger: false }}
          rowKey="id"
          scroll={{ x: 900 }}
        />
      </Card>

      <Modal
        destroyOnHidden
        okText="保存事实"
        onCancel={() => setCreateOpen(false)}
        onOk={() => void form.validateFields().then((value) => create.mutate(value))}
        open={createOpen}
        title="添加商品事实"
      >
        <Form
          form={form}
          initialValues={{
            confidence: 1,
            high_risk: false,
            language: "zh-CN",
            normalized_value: "",
            scope: "PRODUCT",
            source_kind: "MANUAL",
          }}
          layout="vertical"
        >
          <Form.Item label="事实字段" name="fact_key" rules={[{ required: true }]}>
            <Input placeholder="例如：material、capacity、certification" />
          </Form.Item>
          <Form.Item label="事实值" name="value" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item label="规范化值" name="normalized_value">
            <Input placeholder="留空时使用事实值规范化" />
          </Form.Item>
          <Space align="start" wrap>
            <Form.Item label="单位" name="unit"><Input /></Form.Item>
            <Form.Item label="语言" name="language"><Input /></Form.Item>
            <Form.Item label="适用范围" name="scope">
              <Select
                options={[
                  { label: "整个商品", value: "PRODUCT" },
                  { label: "指定 SKU", value: "SKU" },
                ]}
                style={{ width: 140 }}
              />
            </Form.Item>
          </Space>
          <Form.Item noStyle shouldUpdate={(previous, current) => previous.scope !== current.scope}>
            {({ getFieldValue }) =>
              getFieldValue("scope") === "SKU" ? (
                <Form.Item label="SKU ID" name="sku_id" rules={[{ required: true }]}>
                  <Input />
                </Form.Item>
              ) : null
            }
          </Form.Item>
          <Form.Item label="来源类型" name="source_kind" rules={[{ required: true }]}>
            <Select
              options={[
                { label: "人工录入", value: "MANUAL" },
                { label: "来源快照字段", value: "SNAPSHOT_FIELD" },
                { label: "素材证据", value: "ASSET" },
              ]}
            />
          </Form.Item>
          <Form.Item label="来源位置" name="source_ref" rules={[{ required: true }]}>
            <Input placeholder="例如：snapshot:20#attributes.material" />
          </Form.Item>
          <Space align="center">
            <Form.Item label="置信度" name="confidence">
              <InputNumber max={1} min={0} step={0.05} />
            </Form.Item>
            <Form.Item name="high_risk" valuePropName="checked">
              <Checkbox>高风险事实</Checkbox>
            </Form.Item>
          </Space>
        </Form>
      </Modal>

      <Modal
        footer={null}
        onCancel={() => setConflictAnchor(null)}
        open={Boolean(conflictAnchor)}
        title={`裁决冲突 · ${conflictAnchor?.fact_key ?? ""}`}
      >
        <Paragraph type="secondary">
          选择一条作为当前准确事实；同组其他冲突值将被驳回并保留审计记录。
        </Paragraph>
        <Space orientation="vertical" style={{ width: "100%" }}>
          {conflictGroup.map((item) => (
            <Card key={item.id} size="small">
              <Space orientation="vertical">
                <Text strong>{item.value}{item.unit ? ` ${item.unit}` : ""}</Text>
                <Text type="secondary">{item.source_ref}</Text>
                <Button
                  loading={resolve.isPending}
                  onClick={() => resolve.mutate(item)}
                  type="primary"
                >
                  选为准确信息
                </Button>
              </Space>
            </Card>
          ))}
        </Space>
      </Modal>
    </main>
  );
}

function safeError(error: unknown) {
  if (error instanceof ApiError) {
    const labels: Record<string, string> = {
      FACT_PACKAGE_CONFLICT_BLOCKED: "仍有未裁决冲突，暂时不能冻结",
      FACT_PACKAGE_UNCONFIRMED_HIGH_RISK: "高风险事实尚未确认，暂时不能冻结",
      FACT_VERSION_CONFLICT: "事实已被其他成员更新，请刷新后重试",
    };
    return labels[error.code] ?? error.message;
  }
  return "事实证据暂时无法处理，请稍后重试";
}
