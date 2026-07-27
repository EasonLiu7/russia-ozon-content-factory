import type {
  ImportJobListItem,
  ImportJobStatus,
} from "./api";

export const IMPORT_FAST_POLL_WINDOW_MS = 30_000;

const POLLING_STATUSES = new Set<ImportJobStatus>([
  "UPLOADING",
  "READY_TO_CONFIRM",
  "QUEUED",
  "VALIDATING",
  "SPLITTING_SKUS",
  "FAILED_RETRYABLE",
]);

const FAILURE_MESSAGES: Readonly<Record<string, string>> = {
  IMPORT_CONTRACT_INVALID: "清单格式或内容不符合要求，请修正后重新导入",
  IMPORT_SECRET_FIELD_DETECTED: "清单包含不允许上传的敏感字段",
  IMPORT_ACCOUNT_SCOPE_MISMATCH: "当前账号不能使用这批上传资料",
  UPLOAD_BATCH_INCOMPLETE: "上传资料尚未完整确认，请检查素材后重新导入",
  IMPORT_MANIFEST_DIGEST_MISMATCH: "清单与已确认上传资料不一致",
  IMPORT_ASSET_MISMATCH: "素材与清单声明不一致，请修正后重新导入",
  BROKER_TEMPORARILY_UNAVAILABLE: "服务暂时不可用，系统正在自动重试",
  DATABASE_TEMPORARILY_UNAVAILABLE: "服务暂时不可用，系统正在自动重试",
  IMPORT_RETRY_EXHAUSTED: "自动重试已耗尽，请修正资料后重新导入",
};

export const IMPORT_STATUS_LABELS: Readonly<Record<ImportJobStatus, string>> = {
  UPLOADING: "上传中",
  READY_TO_CONFIRM: "待确认",
  QUEUED: "已排队",
  VALIDATING: "校验中",
  SPLITTING_SKUS: "拆分 SKU 中",
  SUCCEEDED: "已成功",
  FAILED_RETRYABLE: "自动重试中",
  FAILED_BLOCKED: "已阻塞",
};

export function getImportRefetchInterval(
  statuses: readonly ImportJobStatus[],
  activeForMs: number,
): 2_000 | 5_000 | false {
  if (!statuses.some((status) => POLLING_STATUSES.has(status))) {
    return false;
  }
  return activeForMs < IMPORT_FAST_POLL_WINDOW_MS ? 2_000 : 5_000;
}

export interface FormattedImportFailure {
  message: string;
  reference: string;
}

export function formatImportFailure(
  item: ImportJobListItem,
): FormattedImportFailure {
  const message =
    (item.error_code ? FAILURE_MESSAGES[item.error_code] : undefined) ??
    "导入任务遇到未识别错误";
  const reference = item.last_error_request_id
    ? `请求 ID：${item.last_error_request_id}`
    : `任务 ID：${item.id}，请联系技术支持`;

  return { message, reference };
}
