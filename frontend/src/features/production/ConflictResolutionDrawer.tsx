import { Button, Descriptions, Drawer, Space, Typography } from "antd";

import { selectionLabel } from "./productionLabels";
import type { ProductSku, ProductionDraft } from "./types";

const QUANTITY_LABELS = {
  main: "主图数量",
  scene: "场景图数量",
  benefit: "卖点图数量",
  dimension: "尺寸图数量",
  usage: "使用图数量",
  package: "包装清单图数量",
  comparison: "对比图数量",
} as const;

export interface ProductionConfigDiff {
  key: string;
  label: string;
  localValue: string;
  serverValue: string;
}

export function diffProductionConfig(
  draft: ProductionDraft,
  server: ProductSku,
): readonly ProductionConfigDiff[] {
  const differences: ProductionConfigDiff[] = [];
  if (draft.selectionStatus !== server.selection_status) {
    differences.push({
      key: "selectionStatus",
      label: "制作选择",
      localValue: selectionLabel(draft.selectionStatus),
      serverValue: selectionLabel(server.selection_status),
    });
  }
  for (const [key, label] of Object.entries(QUANTITY_LABELS) as [
    keyof typeof QUANTITY_LABELS,
    string,
  ][]) {
    if (draft.quantities[key] !== server.quantities[key]) {
      differences.push({
        key,
        label,
        localValue: String(draft.quantities[key]),
        serverValue: String(server.quantities[key]),
      });
    }
  }
  if (draft.insufficientReason !== server.insufficient_reason) {
    differences.push({
      key: "insufficientReason",
      label: "资料不足原因",
      localValue: draft.insufficientReason || "未填写",
      serverValue: server.insufficient_reason || "未填写",
    });
  }
  return differences;
}

type ConflictResolutionDrawerProps = {
  conflictHintVersion: number | null;
  draft: ProductionDraft;
  onClose: () => void;
  onResubmit: () => void;
  onUseServer: () => void;
  open: boolean;
  server: ProductSku;
};

export function ConflictResolutionDrawer({
  conflictHintVersion,
  draft,
  onClose,
  onResubmit,
  onUseServer,
  open,
  server,
}: ConflictResolutionDrawerProps) {
  const differences = diffProductionConfig(draft, server);
  return (
    <Drawer onClose={onClose} open={open} size="large" title="SKU 配置并发冲突">
      <Space orientation="vertical" size="large" style={{ width: "100%" }}>
        <Typography.Text>
          {conflictHintVersion === null
            ? `权威读取版本 ${server.version}`
            : `冲突提示版本 ${conflictHintVersion}；权威读取版本 ${server.version}`}
        </Typography.Text>
        <Descriptions bordered column={1} size="small">
          {differences.map((difference) => (
            <Descriptions.Item key={difference.key} label={difference.label}>
              本地草稿：{difference.localValue}；服务器：{difference.serverValue}
            </Descriptions.Item>
          ))}
        </Descriptions>
        <Typography.Text type="secondary">
          系统不会静默覆盖。请选择采用服务器值，或以最新版本重新提交当前本地草稿。
        </Typography.Text>
        <Space wrap>
          <Button onClick={onUseServer}>使用服务器值</Button>
          <Button onClick={onResubmit} type="primary">
            基于版本 {server.version} 重交本地草稿
          </Button>
        </Space>
      </Space>
    </Drawer>
  );
}
