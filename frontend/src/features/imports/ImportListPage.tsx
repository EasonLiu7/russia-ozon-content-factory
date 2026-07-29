import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Empty,
  Flex,
  Pagination,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from "antd";
import {
  cloneElement,
  isValidElement,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactElement,
} from "react";
import { Link } from "react-router-dom";

import { MagicCard } from "@/components/magicui/magic-card";
import { AuditDrawer } from "@/features/audit/AuditDrawer";
import { useOptionalOrganization } from "@/features/organization/OrganizationProvider";
import { ApiError } from "@/shared/api/errors";

import {
  listImports,
  type ImportJobListItem,
  type ImportJobStatus,
} from "./api";
import {
  formatImportFailure,
  getImportRefetchInterval,
  IMPORT_STATUS_LABELS,
} from "./importStatus";
import { ImportUploadDrawer } from "./ImportUploadDrawer";
import { importQueryKeys } from "./queryKeys";

const PAGE_SIZE = 20;
type StatusFilter = ImportJobStatus | "ALL";
const ACTIVE_STATUSES = new Set<ImportJobStatus>([
  "UPLOADING",
  "READY_TO_CONFIRM",
  "QUEUED",
  "VALIDATING",
  "SPLITTING_SKUS",
]);

const STATUS_OPTIONS: {
  label: string;
  value: StatusFilter;
}[] = [
  { label: "全部状态", value: "ALL" },
  ...(
    Object.entries(IMPORT_STATUS_LABELS) as [
      ImportJobStatus,
      string,
    ][]
  ).map(([value, label]) => ({ label, value })),
];

const STATUS_COLORS: Readonly<Record<ImportJobStatus, string>> = {
  UPLOADING: "processing",
  READY_TO_CONFIRM: "gold",
  QUEUED: "blue",
  VALIDATING: "cyan",
  SPLITTING_SKUS: "geekblue",
  SUCCEEDED: "success",
  FAILED_RETRYABLE: "warning",
  FAILED_BLOCKED: "error",
};

function formatTime(value: string | null): string {
  if (!value) {
    return "—";
  }
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) {
    return "—";
  }
  return new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function queryErrorMessage(error: unknown): {
  message: string;
  description?: string;
} {
  if (error instanceof ApiError) {
    if (error.status === 403) {
      return { message: "当前账号能力不足" };
    }
    return {
      message: "导入任务加载失败，请稍后重试",
      ...(error.requestId
        ? { description: `请求 ID：${error.requestId}` }
        : {}),
    };
  }
  return { message: "网络连接异常，暂时无法加载导入任务" };
}

export function ImportListPage() {
  const organization = useOptionalOrganization();
  const queryClient = useQueryClient();
  const [cursorNavigation, setCursorNavigation] = useState<{
    pageIndex: number;
    cursorStack: readonly (string | null)[];
  }>({
    pageIndex: 0,
    cursorStack: [null],
  });
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [auditEntity, setAuditEntity] = useState<{
    id: string;
    label: string;
  } | null>(null);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const pollingStartedAtRef = useRef<number | null>(null);
  const pollingQueryIdentityRef = useRef<string | null>(null);
  const { cursorStack, pageIndex } = cursorNavigation;
  const cursor = cursorStack[pageIndex] ?? null;
  const status = statusFilter === "ALL" ? null : statusFilter;
  const pollingQueryIdentity = JSON.stringify([status, cursor]);

  const importsQuery = useQuery({
    queryKey: importQueryKeys.list(status, cursor),
    queryFn: ({ signal }) =>
      listImports({ cursor, limit: PAGE_SIZE, signal, status }),
    refetchInterval: (query) => {
      if (pollingQueryIdentityRef.current !== pollingQueryIdentity) {
        pollingQueryIdentityRef.current = pollingQueryIdentity;
        pollingStartedAtRef.current = null;
      }
      if (document.visibilityState !== "visible") {
        return false;
      }
      const statuses =
        query.state.data?.items.map((row) => row.status) ?? [];
      if (getImportRefetchInterval(statuses, 0) === false) {
        pollingStartedAtRef.current = null;
        return false;
      }
      pollingStartedAtRef.current ??= Date.now();
      return getImportRefetchInterval(
        statuses,
        Date.now() - pollingStartedAtRef.current,
      );
    },
  });

  useEffect(() => {
    const handleVisibilityChange = () => {
      if (document.visibilityState !== "visible") {
        return;
      }
      void importsQuery.refetch();
    };
    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () =>
      document.removeEventListener(
        "visibilitychange",
        handleVisibilityChange,
      );
  }, [importsQuery.refetch]);

  const handleStatusChange = (nextStatus: StatusFilter) => {
    pollingStartedAtRef.current = null;
    setStatusFilter(nextStatus);
    setCursorNavigation({
      pageIndex: 0,
      cursorStack: [null],
    });
  };

  const goToNextPage = () => {
    const nextCursor = importsQuery.data?.next_cursor;
    if (!nextCursor) {
      return;
    }
    const expectedPageIndex = pageIndex;
    setCursorNavigation((current) => {
      if (current.pageIndex !== expectedPageIndex) {
        return current;
      }
      return {
        pageIndex: current.pageIndex + 1,
        cursorStack: [
          ...current.cursorStack.slice(0, current.pageIndex + 1),
          nextCursor,
        ],
      };
    });
  };

  const goToPreviousPage = () => {
    const expectedPageIndex = pageIndex;
    setCursorNavigation((current) => {
      if (current.pageIndex !== expectedPageIndex) {
        return current;
      }
      return {
        ...current,
        pageIndex: Math.max(0, current.pageIndex - 1),
      };
    });
  };

  const columns = useMemo<TableColumnsType<ImportJobListItem>>(
    () => [
      {
        dataIndex: "title_zh",
        key: "product",
        render: (_value, row) => (
          <Space orientation="vertical" size={0}>
            <Typography.Text strong>{row.title_zh}</Typography.Text>
            <Typography.Text type="secondary">
              来源商品编号：{row.supplier_product_id}
            </Typography.Text>
          </Space>
        ),
        title: "自有商品",
        width: 220,
      },
      {
        dataIndex: "id",
        key: "id",
        render: (value: string) => (
          <Typography.Text
            copyable={{ text: value, tooltips: ["复制完整任务编号", "已复制"] }}
          >
            {value.slice(0, 8)}
          </Typography.Text>
        ),
        title: "任务编号",
        width: 150,
      },
      {
        dataIndex: "status",
        key: "status",
        render: (value: ImportJobStatus) => (
          <Tag color={STATUS_COLORS[value]}>{IMPORT_STATUS_LABELS[value]}</Tag>
        ),
        title: "处理状态",
        width: 130,
      },
      {
        dataIndex: "declared_sku_count",
        key: "declared_sku_count",
        title: "SKU",
        width: 90,
      },
      {
        dataIndex: "declared_asset_count",
        key: "declared_asset_count",
        title: "素材",
        width: 90,
      },
      {
        dataIndex: "created_at",
        key: "created_at",
        render: formatTime,
        title: "创建时间",
        width: 170,
      },
      {
        key: "generated_products",
        render: (_value, row) => {
          if (!row.source_product_id && !row.snapshot_id) {
            return (
              <Typography.Text type="secondary">尚未生成</Typography.Text>
            );
          }
          return (
            <Space orientation="vertical" size={0}>
              {row.source_product_id ? (
                <Typography.Text
                  copyable={{
                    text: row.source_product_id,
                    tooltips: ["复制完整商品编号", "已复制"],
                  }}
                >
                  商品 {row.source_product_id.slice(0, 8)}
                </Typography.Text>
              ) : null}
              {row.snapshot_id ? (
                <Typography.Text
                  copyable={{
                    text: row.snapshot_id,
                    tooltips: ["复制完整快照编号", "已复制"],
                  }}
                >
                  快照 {row.snapshot_id.slice(0, 8)}
                </Typography.Text>
              ) : null}
            </Space>
          );
        },
        title: "已生成产物",
        width: 190,
      },
      {
        key: "failure",
        render: (_value, row) => {
          if (
            row.status !== "FAILED_RETRYABLE" &&
            row.status !== "FAILED_BLOCKED"
          ) {
            return "—";
          }
          const failure = formatImportFailure(row);
          return (
            <Space orientation="vertical" size={0}>
              <Typography.Text>{failure.message}</Typography.Text>
              <Typography.Text copyable type="secondary">
                {failure.reference}
              </Typography.Text>
              {row.status === "FAILED_RETRYABLE" ? (
                <Typography.Text type="secondary">
                  已重试 {row.retry_count} 次；下次重试：
                  {formatTime(row.next_retry_at)}
                </Typography.Text>
              ) : null}
            </Space>
          );
        },
        title: "异常与恢复",
      },
      {
        dataIndex: "updated_at",
        key: "updated_at",
        render: formatTime,
        title: "最近更新",
        width: 170,
      },
      {
        key: "actions",
        render: (_value, row) => {
          let rowAction: ReactElement | null = null;
          if (row.status === "FAILED_RETRYABLE") {
            rowAction = (
              <Button
                onClick={() => void importsQuery.refetch()}
                size="small"
              >
                刷新状态
              </Button>
            );
          }
          if (row.status === "FAILED_BLOCKED") {
            rowAction = (
              <Button onClick={() => setDrawerOpen(true)} size="small">
                修正后重新导入
              </Button>
            );
          }
          if (row.status === "SUCCEEDED" && row.source_product_id) {
            rowAction = (
              <Link
                to={
                  organization
                    ? organization.path(
                        `/products/${encodeURIComponent(row.source_product_id)}/skus`,
                      )
                    : `/workspace/products/${encodeURIComponent(row.source_product_id)}/skus`
                }
              >
                配置 SKU
              </Link>
            );
          }
          return (
            <Space wrap>
              {rowAction}
              <Button
                aria-label={`查看审计 ${row.title_zh}`}
                onClick={() =>
                  setAuditEntity({ id: row.id, label: row.title_zh })
                }
                size="small"
                type="link"
              >
                审计
              </Button>
            </Space>
          );
        },
        title: "结果与操作",
        width: 220,
      },
    ],
    [importsQuery, organization],
  );

  const rows = importsQuery.data?.items ?? [];
  const activeCount = rows.filter(
    (row) => ACTIVE_STATUSES.has(row.status),
  ).length;
  const failureCount = rows.filter(
    (row) =>
      row.status === "FAILED_RETRYABLE" ||
      row.status === "FAILED_BLOCKED",
  ).length;
  const queryError = importsQuery.error
    ? queryErrorMessage(importsQuery.error)
    : null;
  const capabilityDenied =
    importsQuery.error instanceof ApiError &&
    importsQuery.error.status === 403;
  const paginationTotal =
    (pageIndex + 1) * PAGE_SIZE +
    (importsQuery.data?.next_cursor ? 1 : 0);

  return (
    <main>
      <Flex align="center" justify="space-between" wrap>
        <div>
          <Typography.Title level={2}>自有商品导入</Typography.Title>
          <Typography.Paragraph type="secondary">
            当前仅支持导入已按 1688 清单 v1.1
            整理、且包含素材文件的自有或合作货盘；网页抓取请进入“采集任务”，通用
            Excel/CSV 自有货盘模板仍在规划。
          </Typography.Paragraph>
        </div>
        {capabilityDenied ? null : (
          <Button onClick={() => setDrawerOpen(true)} type="primary">
            新建自有商品导入
          </Button>
        )}
      </Flex>

      <Flex gap="middle" style={{ marginBlockEnd: 20 }} wrap>
        {[
          ["当前页任务", rows.length],
          ["处理中", activeCount],
          ["需关注", failureCount],
        ].map(([label, value]) => (
          <MagicCard
            key={label}
            style={{ minWidth: 150, padding: 16 }}
          >
            <Typography.Text type="secondary">{label}</Typography.Text>
            <Typography.Title level={3} style={{ margin: 0 }}>
              {value}
            </Typography.Title>
          </MagicCard>
        ))}
      </Flex>

      <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
        <Select<StatusFilter>
          aria-label="导入状态筛选"
          onChange={handleStatusChange}
          options={STATUS_OPTIONS}
          style={{ width: 200 }}
          value={statusFilter}
          virtual={false}
        />

        {queryError ? (
          <Alert
            action={
              capabilityDenied ? null : (
                <Button
                  onClick={() => void importsQuery.refetch()}
                  size="small"
                >
                  重新加载
                </Button>
              )
            }
            description={queryError.description}
            showIcon
            title={queryError.message}
            type="error"
          />
        ) : null}

        <Table<ImportJobListItem>
          columns={columns}
          dataSource={rows}
          loading={importsQuery.isLoading}
          locale={{
            emptyText: (
              <MagicCard style={{ padding: 24 }}>
                <Empty description="当前筛选条件下暂无自有商品导入任务" />
              </MagicCard>
            ),
          }}
          pagination={false}
          rowKey="id"
          scroll={{ x: 1_400 }}
        />

        <Pagination
          current={pageIndex + 1}
          itemRender={(_page, type, originalElement) => {
            if (
              (type === "prev" || type === "next") &&
              isValidElement(originalElement)
            ) {
              return cloneElement(
                originalElement as ReactElement<{
                  "aria-label"?: string;
                }>,
                {
                  "aria-label": type === "prev" ? "上一页" : "下一页",
                },
              );
            }
            return originalElement;
          }}
          onChange={(nextPage) => {
            if (nextPage > pageIndex + 1) {
              goToNextPage();
            } else if (nextPage < pageIndex + 1) {
              goToPreviousPage();
            }
          }}
          pageSize={PAGE_SIZE}
          showSizeChanger={false}
          total={paginationTotal}
        />
      </Space>

      <ImportUploadDrawer
        onClose={() => setDrawerOpen(false)}
        onCompleted={() => {
          setDrawerOpen(false);
          void queryClient.invalidateQueries({
            queryKey: importQueryKeys.lists(),
          });
        }}
        open={drawerOpen && !capabilityDenied}
      />
      <AuditDrawer
        entityId={auditEntity?.id ?? ""}
        entityLabel={auditEntity?.label ?? "自有商品导入任务"}
        entityType="import_job"
        onClose={() => setAuditEntity(null)}
        open={auditEntity !== null}
      />
    </main>
  );
}
