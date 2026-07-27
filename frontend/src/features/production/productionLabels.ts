import type { ProductionSelectionStatus } from "./types";

type SkuLifecycleStatus =
  | "ACTIVE"
  | "REVIEW_REQUIRED"
  | "MISSING_LATEST"
  | "RETIRED_CONFIRMED";

type ProductionBlocker =
  | "SELECTION_PENDING"
  | "SELECTION_NOT_SELECTED"
  | "SELECTION_INSUFFICIENT_DATA"
  | "QUANTITY_INVALID"
  | "CONFIG_VERSION_INVALID"
  | "SKU_NOT_ELIGIBLE"
  | "DIMENSION_EVIDENCE_STALE"
  | "SKU_IDENTITY_REVIEW_REQUIRED"
  | "SKU_LIFECYCLE_BLOCKED"
  | "SNAPSHOT_NOT_CONFIRMED";

const LIFECYCLE_LABELS: Record<SkuLifecycleStatus, string> = {
  ACTIVE: "正常",
  REVIEW_REQUIRED: "待人工复核",
  MISSING_LATEST: "最新快照未出现",
  RETIRED_CONFIRMED: "已确认下架",
};

const SELECTION_LABELS: Record<ProductionSelectionStatus, string> = {
  PENDING: "待确认",
  SELECTED: "需要制作",
  NOT_SELECTED: "不需要制作",
  INSUFFICIENT_DATA: "资料不足",
};

const BLOCKER_LABELS: Record<ProductionBlocker, string> = {
  SELECTION_PENDING: "制作选择仍待确认",
  SELECTION_NOT_SELECTED: "SKU 已设为不制作",
  SELECTION_INSUFFICIENT_DATA: "SKU 资料不足",
  QUANTITY_INVALID: "图片数量配置无效",
  CONFIG_VERSION_INVALID: "制作配置版本无效",
  SKU_NOT_ELIGIBLE: "SKU 当前不符合制作条件",
  DIMENSION_EVIDENCE_STALE: "尺寸证据已过期，需要重新确认",
  SKU_IDENTITY_REVIEW_REQUIRED: "SKU 身份需要人工复核",
  SKU_LIFECYCLE_BLOCKED: "SKU 当前生命周期不允许制作",
  SNAPSHOT_NOT_CONFIRMED: "缺少可用于制作的已确认快照",
};

function labelFromMap<T extends string>(
  value: string,
  labels: Record<T, string>,
  fallback: string,
) {
  return Object.prototype.hasOwnProperty.call(labels, value)
    ? labels[value as T]
    : fallback;
}

export function lifecycleLabel(value: string) {
  return labelFromMap(value, LIFECYCLE_LABELS, "未知生命周期状态");
}

export function selectionLabel(value: string) {
  return labelFromMap(value, SELECTION_LABELS, "未知制作状态");
}

export function blockerLabel(value: string) {
  return labelFromMap(value, BLOCKER_LABELS, "未知制作阻塞原因");
}
