import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Drawer,
  Empty,
  Space,
  Spin,
  Typography,
} from "antd";
import { useEffect, useState } from "react";

import { ApiError } from "@/shared/api/errors";

import { getAuditEvents } from "./api";
import type { AuditEntityType, AuditEvent } from "./types";

const PAGE_SIZE = 20;
const DIGEST_PATTERN = /^[a-f0-9]{64}$/iu;

const ACTION_LABELS: Readonly<Record<string, string>> = {
  "imports.job.created": "创建导入任务",
  "imports.job.confirmed": "确认导入任务",
  "production.config.updated": "更新制作配置",
};

const STATUS_LABELS: Readonly<Record<string, string>> = {
  DRAFT: "草稿",
  QUEUED: "已进入处理队列",
};

const SELECTION_LABELS: Readonly<Record<string, string>> = {
  PENDING: "待确认",
  SELECTED: "需要制作",
  NOT_SELECTED: "不需要制作",
  INSUFFICIENT_DATA: "资料不足",
};

const QUANTITY_LABELS: Readonly<Record<string, string>> = {
  main: "主图",
  scene: "场景图",
  benefit: "卖点图",
  dimension: "尺寸图",
  usage: "使用图",
  package: "包装清单图",
  comparison: "对比图",
};

function formatTime(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) {
    return "时间未知";
  }
  return new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "medium",
    timeStyle: "medium",
  }).format(parsed);
}

function optionalSelection(value: unknown): string | null {
  if (value === null) {
    return "无";
  }
  return typeof value === "string" ? SELECTION_LABELS[value] ?? null : null;
}

function optionalVersion(value: unknown): string | null {
  return value === null
    ? "无"
    : typeOfNonNegativeInteger(value)
      ? String(value)
      : null;
}

function typeOfNonNegativeInteger(value: unknown): value is number {
  return Number.isInteger(value) && (value as number) >= 0;
}

function projectContext(event: AuditEvent): readonly string[] {
  const context = event.context;
  if (!context || typeof context !== "object" || Array.isArray(context)) {
    return [];
  }

  if (event.action === "imports.job.created") {
    return context.status === "DRAFT" ? ["任务状态：草稿"] : [];
  }
  if (event.action === "imports.job.confirmed") {
    const rows: string[] = [];
    if (context.status === "QUEUED") {
      rows.push(`任务状态：${STATUS_LABELS.QUEUED}`);
    }
    if (
      typeOfNonNegativeInteger(context.dispatch_generation) &&
      context.dispatch_generation > 0
    ) {
      rows.push(`调度代次：${context.dispatch_generation}`);
    }
    return rows;
  }
  if (event.action !== "production.config.updated") {
    return [];
  }

  const rows: string[] = [];
  const previousSelection = optionalSelection(
    context.previous_selection_status,
  );
  const selection = optionalSelection(context.selection_status);
  if (previousSelection !== null && selection !== null) {
    rows.push(`制作选择：${previousSelection} → ${selection}`);
  }
  const previousVersion = optionalVersion(context.previous_version);
  const version = optionalVersion(context.version);
  if (previousVersion !== null && version !== null) {
    rows.push(`配置版本：${previousVersion} → ${version}`);
  }
  const quantities = context.quantities;
  if (
    quantities &&
    typeof quantities === "object" &&
    !Array.isArray(quantities)
  ) {
    for (const [key, label] of Object.entries(QUANTITY_LABELS)) {
      const value = (quantities as Record<string, unknown>)[key];
      if (typeOfNonNegativeInteger(value) && value <= 10) {
        rows.push(`${label}：${value}`);
      }
    }
  }
  if (typeof context.quantities_cleared === "boolean") {
    rows.push(
      context.quantities_cleared ? "图片数量已清空" : "图片数量未被清空",
    );
  }
  return rows;
}

function safeDigest(value: string | null): string | null {
  return value && DIGEST_PATTERN.test(value) ? value : null;
}

function AuditEventCard({ event }: { event: AuditEvent }) {
  const [digestExpanded, setDigestExpanded] = useState(false);
  const contextRows = projectContext(event);
  const beforeDigest = safeDigest(event.before_digest);
  const afterDigest = safeDigest(event.after_digest);

  return (
    <Card
      size="small"
      title={ACTION_LABELS[event.action] ?? "其他审计操作"}
    >
      <Space orientation="vertical" size="small" style={{ width: "100%" }}>
        <Typography.Text type="secondary">
          {formatTime(event.created_at)}
        </Typography.Text>
        <Space wrap>
          <Typography.Text>请求 ID：{event.request_id}</Typography.Text>
          <Button
            aria-label="复制请求 ID"
            onClick={() => {
              void navigator.clipboard
                ?.writeText(event.request_id)
                .catch(() => undefined);
            }}
            size="small"
          >
            复制
          </Button>
        </Space>
        {contextRows.length > 0 ? (
          <Space orientation="vertical" size={2}>
            {contextRows.map((row) => (
              <Typography.Text key={row}>{row}</Typography.Text>
            ))}
          </Space>
        ) : (
          <Typography.Text type="secondary">无可展示的业务摘要</Typography.Text>
        )}
        {beforeDigest || afterDigest ? (
          <>
            <Button
              aria-expanded={digestExpanded}
              aria-label={
                digestExpanded ? "收起内容摘要" : "展开内容摘要"
              }
              onClick={() => setDigestExpanded((current) => !current)}
              size="small"
              type="text"
            >
              内容摘要
            </Button>
            {digestExpanded ? (
              <Space orientation="vertical" size={2}>
                {beforeDigest ? (
                  <Typography.Text code>
                    变更前摘要：{beforeDigest}
                  </Typography.Text>
                ) : null}
                {afterDigest ? (
                  <Typography.Text code>
                    变更后摘要：{afterDigest}
                  </Typography.Text>
                ) : null}
              </Space>
            ) : null}
          </>
        ) : null}
      </Space>
    </Card>
  );
}

export type AuditDrawerProps = {
  entityId: string;
  entityLabel: string;
  entityType: AuditEntityType;
  onClose: () => void;
  open: boolean;
};

function AuditDrawerContent({
  entityId,
  entityType,
}: Pick<AuditDrawerProps, "entityId" | "entityType">) {
  const [cursorNavigation, setCursorNavigation] = useState<{
    pageIndex: number;
    cursors: readonly (string | null)[];
  }>({ pageIndex: 0, cursors: [null] });
  const { cursors, pageIndex } = cursorNavigation;
  const cursor = cursors[pageIndex] ?? null;
  const queryRoot = ["audit-events", entityType, entityId] as const;
  const query = useQuery({
    queryFn: ({ signal }) =>
      getAuditEvents({
        cursor,
        entityId,
        entityType,
        limit: PAGE_SIZE,
        signal,
      }),
    queryKey: [...queryRoot, cursor],
  });
  const capabilityDenied =
    query.error instanceof ApiError && query.error.status === 403;

  return (
    <>
      {query.isPending ? <Spin aria-label="正在加载审计记录" /> : null}
      {query.isError ? (
        <Alert
          action={
            capabilityDenied ? null : (
              <Button onClick={() => void query.refetch()} size="small">
                重新加载
              </Button>
            )
          }
          title={
            capabilityDenied
              ? "当前账号无权查看审计记录"
              : "审计记录暂时无法加载"
          }
          showIcon
          type="error"
        />
      ) : null}
      {query.isSuccess && query.data.items.length === 0 ? (
        <Empty description="当前账号暂无可展示记录" />
      ) : null}
      {query.isSuccess && query.data.items.length > 0 ? (
        <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
          {query.data.items.map((event) => (
            <AuditEventCard event={event} key={event.id} />
          ))}
        </Space>
      ) : null}
      {query.isSuccess ? (
        <Space style={{ marginBlockStart: 20 }}>
          <Button
            aria-label="上一页审计记录"
            disabled={pageIndex === 0}
            onClick={() =>
              setCursorNavigation((current) => ({
                ...current,
                pageIndex: Math.max(0, current.pageIndex - 1),
              }))
            }
          >
            上一页
          </Button>
          <Button
            aria-label="下一页审计记录"
            disabled={!query.data.next_cursor}
            onClick={() => {
              const nextCursor = query.data.next_cursor;
              if (!nextCursor) {
                return;
              }
              setCursorNavigation((current) => ({
                pageIndex: current.pageIndex + 1,
                cursors: [
                  ...current.cursors.slice(0, current.pageIndex + 1),
                  nextCursor,
                ],
              }));
            }}
          >
            下一页
          </Button>
        </Space>
      ) : null}
    </>
  );
}

export function AuditDrawer({
  entityId,
  entityLabel,
  entityType,
  onClose,
  open,
}: AuditDrawerProps) {
  const queryClient = useQueryClient();

  useEffect(() => {
    if (open) {
      return;
    }
    const queryKey = ["audit-events", entityType, entityId] as const;
    void queryClient.cancelQueries({ queryKey });
    queryClient.removeQueries({ queryKey });
  }, [open, queryClient, entityId, entityType]);

  const close = () => {
    const queryKey = ["audit-events", entityType, entityId] as const;
    void queryClient.cancelQueries({ queryKey });
    queryClient.removeQueries({ queryKey });
    onClose();
  };

  return (
    <Drawer
      closable={false}
      destroyOnHidden
      footer={
        <Button aria-label="关闭" onClick={close}>
          关闭
        </Button>
      }
      onClose={close}
      open={open}
      size="large"
      title={`审计记录 · ${entityLabel}`}
    >
      {open ? (
        <AuditDrawerContent
          entityId={entityId}
          entityType={entityType}
          key={`${entityType}:${entityId}`}
        />
      ) : null}
    </Drawer>
  );
}
