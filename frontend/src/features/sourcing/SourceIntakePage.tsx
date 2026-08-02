import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Input,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  Upload,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";
import { Link } from "react-router";

import { CapabilityImplementationNotice } from "@/app-shell/CapabilityImplementationNotice";
import { WorkflowNavigator } from "@/features/merchandising/WorkflowNavigator";
import { ApiError } from "@/shared/api/errors";

import { createSourceIntakeTask, listSourceIntakeTasks } from "./api";
import type { SourceIntakeItem, SourceIntakeTask } from "./types";


const { Paragraph, Text, Title } = Typography;
const queryKey = ["source-intake-tasks"] as const;

const taskStatus = {
  WAITING_EXECUTOR: { color: "processing", label: "等待本地采集器" },
  COMPLETED: { color: "success", label: "已完成" },
  PARTIAL_FAILED: { color: "warning", label: "部分失败" },
  FAILED: { color: "error", label: "失败" },
} as const;

const itemStatus = {
  WAITING_EXECUTOR: "待采集",
  ACCEPTED: "已接纳",
  REUSED: "复用快照",
  DUPLICATE: "任务内重复",
  FAILED: "无法识别",
} as const;

type SourceWorkspaceMode = "INTAKE" | "TASKS" | "ADAPTER";

export function SourceIntakePage() {
  return <SourceWorkspace mode="INTAKE" />;
}

export function SourceTaskPage() {
  return <SourceWorkspace mode="TASKS" />;
}

export function SourceAdapterPage() {
  return <SourceWorkspace mode="ADAPTER" />;
}

function SourceWorkspace({ mode }: { mode: SourceWorkspaceMode }) {
  const client = useQueryClient();
  const [rawLinks, setRawLinks] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);
  const query = useQuery({ queryKey, queryFn: ({ signal }) => listSourceIntakeTasks(signal) });
  const links = useMemo(
    () => rawLinks.split(/\r?\n/).map((value) => value.trim()).filter(Boolean),
    [rawLinks],
  );
  const createTask = useMutation({
    mutationFn: () => createSourceIntakeTask(links),
    onError: (error) => setFeedback(safeError(error)),
    onSuccess: async (task) => {
      setFeedback(`采集任务已创建，共 ${task.total_count} 条来源链接`);
      setRawLinks("");
      await client.invalidateQueries({ queryKey });
    },
  });
  const tasks = query.data?.tasks ?? [];
  const columns: ColumnsType<SourceIntakeTask> = [
    {
      title: "采集任务",
      key: "task",
      render: (_, task) => (
        <Space direction="vertical" size={0}>
          <Text strong>{task.id.slice(0, 8)}</Text>
          <Text type="secondary">{task.mode === "LINKS" ? "链接采集" : "本地采集器"}</Text>
        </Space>
      ),
    },
    {
      title: "状态",
      dataIndex: "status",
      render: (value: SourceIntakeTask["status"]) => (
        <Tag color={taskStatus[value].color}>{taskStatus[value].label}</Tag>
      ),
    },
    { title: "总数", dataIndex: "total_count" },
    { title: "已接纳", dataIndex: "accepted_count" },
    { title: "异常/重复", dataIndex: "failed_count" },
    {
      title: "下一步",
      key: "next",
      render: (_, task) => {
        const accepted = task.items.find((item) => (
          ["ACCEPTED", "REUSED"].includes(item.status) && item.source_product_id && item.snapshot_id
        ));
        return accepted
          ? <Link to={`../../products/intake?sourceProductId=${accepted.source_product_id}&snapshotId=${accepted.snapshot_id}&origin=link`}>认领并进入智能编辑</Link>
          : <Text type="secondary">等待来源快照</Text>;
      },
    },
  ];
  const itemColumns: ColumnsType<SourceIntakeItem> = [
    {
      title: "1688 商品",
      render: (_, item) => (
        <Space direction="vertical" size={0}>
          <Text strong>{item.supplier_product_id ?? "不支持的链接"}</Text>
          <Text type="secondary" ellipsis={{ tooltip: item.submitted_url }}>
            {item.submitted_url}
          </Text>
        </Space>
      ),
    },
    {
      title: "处理状态",
      render: (_, item) => (
        <Tag color={item.status === "FAILED" ? "error" : "default"}>
          {itemStatus[item.status]}
        </Tag>
      ),
    },
    { title: "失败代码", dataIndex: "failure_code", render: (value) => value ?? "—" },
    {
      title: "操作",
      key: "action",
      render: (_, item) => item.source_product_id && item.snapshot_id && ["ACCEPTED", "REUSED"].includes(item.status)
        ? <Link to={`../../products/intake?sourceProductId=${item.source_product_id}&snapshotId=${item.snapshot_id}&origin=link`}>认领并进入智能编辑</Link>
        : <Text type="secondary">等待采集完成</Text>,
    },
  ];

  async function loadTextFile(file: File) {
    setRawLinks(await file.text());
    return false;
  }

  return (
    <main style={{ padding: 24, width: "100%" }}>
      <Space direction="vertical" size={20} style={{ width: "100%" }}>
        <div>
          <Text type="secondary">选品与货源 / 货源中心</Text>
          <Title level={2} style={{ margin: "6px 0" }}>
            {mode === "INTAKE" ? "单个 / 多链接采集" : mode === "TASKS" ? "采集任务" : "插件与来源链接导入"}
          </Title>
          <Paragraph type="secondary">
            {mode === "INTAKE"
              ? "手动提交单个、多个或批量 1688 商品链接，先形成来源候选与可追踪快照，不直接覆盖标准商品。"
              : mode === "TASKS"
                ? "按任务查看采集、去重、接纳和失败结果；每条来源链接都保留处理状态与快照去向。"
                : "把用户电脑上的授权采集器作为执行终端交接任务；云端不接收 Cookie、浏览器 Profile 或登录会话。"}
          </Paragraph>
        </div>
        <CapabilityImplementationNotice
          capabilityId={mode === "INTAKE" ? "source-hub-016" : mode === "TASKS" ? "source-collection-tasks" : "source-hub-020"}
        />
        {mode === "INTAKE" ? <WorkflowNavigator current="DISCOVERY" origin="link" /> : null}
        <Alert
          showIcon
          type="info"
          message="网页端只保存来源链接与任务状态"
          description="登录态、验证码和平台风控由用户电脑上的授权采集器处理；Cookie、浏览器 Profile、Token 与原始会话不会上传到云端。"
        />
        {feedback ? <Alert closable showIcon message={feedback} onClose={() => setFeedback(null)} /> : null}
        {mode === "INTAKE" ? <Card title="创建链接采集任务">
          <Space direction="vertical" size={12} style={{ width: "100%" }}>
            <Input.TextArea
              aria-label="1688 商品链接"
              autoSize={{ minRows: 5, maxRows: 12 }}
              maxLength={100000}
              placeholder={"每行一个 1688 商品链接，例如：\nhttps://detail.1688.com/offer/123456.html"}
              value={rawLinks}
              onChange={(event) => setRawLinks(event.target.value)}
            />
            <Space wrap>
              <Button
                type="primary"
                disabled={links.length === 0 || links.length > 500}
                loading={createTask.isPending}
                onClick={() => createTask.mutate()}
              >
                创建采集任务（{links.length}/500）
              </Button>
              <Upload accept=".txt,.csv" beforeUpload={loadTextFile} maxCount={1} showUploadList={false}>
                <Button>从文本文件载入链接</Button>
              </Upload>
              <Link to="../imports">管理自有供应链商品导入</Link>
            </Space>
          </Space>
        </Card> : null}
        <Row gutter={16}>
          <Col xs={24} md={8}><Card><Statistic title="采集任务" value={tasks.length} /></Card></Col>
          <Col xs={24} md={8}><Card><Statistic title="等待采集" value={tasks.filter((x) => x.status === "WAITING_EXECUTOR").length} /></Card></Col>
          <Col xs={24} md={8}><Card><Statistic title="已接纳快照" value={tasks.reduce((sum, x) => sum + x.accepted_count, 0)} /></Card></Col>
        </Row>
        {mode === "ADAPTER" ? (
          <Card title="执行终端交接状态">
            <Alert
              showIcon
              type="warning"
              message="当前为部分实现"
              description="任务交接与结果接纳已具备；执行终端注册、心跳、版本、授权范围、限速和人工接管控制台尚未完成，因此不会显示为已实现。"
            />
            <Table
              style={{ marginTop: 16 }}
              rowKey="id"
              loading={query.isLoading}
              dataSource={tasks.filter((task) => task.status === "WAITING_EXECUTOR" || task.mode === "ADAPTER")}
              pagination={{ pageSize: 20 }}
              columns={[
                { title: "待交接任务", dataIndex: "id", render: (value: string) => value.slice(0, 8) },
                { title: "任务模式", dataIndex: "mode", render: (value) => value === "ADAPTER" ? "本地采集器" : "链接采集" },
                { title: "来源链接", dataIndex: "total_count" },
                { title: "当前状态", dataIndex: "status", render: (value: SourceIntakeTask["status"]) => <Tag color={taskStatus[value].color}>{taskStatus[value].label}</Tag> },
                { title: "执行终端", render: () => <Tag color="warning">等待终端注册能力</Tag> },
              ]}
            />
          </Card>
        ) : null}
        {mode === "TASKS" ? <Card title="采集任务中心">
          {query.isError ? <Alert type="error" showIcon message={safeError(query.error)} /> : null}
          {!query.isLoading && tasks.length === 0 ? (
            <Empty description="还没有货源采集任务" />
          ) : (
            <Table
              columns={columns}
              dataSource={tasks}
              loading={query.isLoading}
              pagination={{ pageSize: 20 }}
              rowKey="id"
              expandable={{
                expandedRowRender: (task) => (
                  <Table columns={itemColumns} dataSource={task.items} pagination={false} rowKey="id" />
                ),
              }}
            />
          )}
        </Card> : null}
        {mode === "INTAKE" ? (
          <Card title="最近创建的采集任务" extra={<Link to="../tasks">查看全部任务</Link>}>
            <Table columns={columns} dataSource={tasks.slice(0, 5)} loading={query.isLoading} pagination={false} rowKey="id" />
          </Card>
        ) : null}
      </Space>
    </main>
  );
}

function safeError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return "货源采集服务暂时不可用，请稍后重试";
}

