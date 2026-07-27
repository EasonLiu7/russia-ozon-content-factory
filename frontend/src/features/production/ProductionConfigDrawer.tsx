import {
  Alert,
  Button,
  Drawer,
  Input,
  InputNumber,
  Radio,
  Space,
  Typography,
} from "antd";

import {
  createProductionDraft,
  validateProductionDraft,
} from "./productionRules";
import type {
  ImageQuantityKey,
  ProductSku,
  ProductionDraft,
  ProductionSelectionStatus,
} from "./types";

const QUANTITY_FIELDS: readonly [ImageQuantityKey, string][] = [
  ["main", "主图"],
  ["scene", "场景图"],
  ["benefit", "卖点图"],
  ["dimension", "尺寸图"],
  ["usage", "使用图"],
  ["package", "包装清单图"],
  ["comparison", "对比图"],
];

type ProductionConfigDrawerProps = {
  draft: ProductionDraft | null;
  onChange: (draft: ProductionDraft) => void;
  onClose: () => void;
  onSave: () => void;
  open: boolean;
  saving?: boolean;
  sku: ProductSku | null;
};

export function ProductionConfigDrawer({
  draft,
  onChange,
  onClose,
  onSave,
  open,
  saving = false,
  sku,
}: ProductionConfigDrawerProps) {
  if (!sku || !draft) {
    return null;
  }

  const validationMessages = validateProductionDraft(draft, {
    dimensionEvidenceStatus: sku.dimension_evidence_status,
  });
  const quantitiesDisabled = draft.selectionStatus !== "SELECTED";

  function updateSelection(selectionStatus: ProductionSelectionStatus) {
    onChange(
      createProductionDraft({
        ...draft!,
        selectionStatus,
      }),
    );
  }

  return (
    <Drawer
      destroyOnHidden
      extra={
        <Space>
          <Button onClick={onClose}>完成编辑</Button>
          <Button
            disabled={validationMessages.length > 0}
            loading={saving}
            onClick={onSave}
            type="primary"
          >
            保存此 SKU
          </Button>
        </Space>
      }
      onClose={onClose}
      open={open}
      size="large"
      title={`配置${sku.supplier_sku_name_zh ?? sku.supplier_sku_id ?? sku.sku_id}`}
    >
      <Space orientation="vertical" size="large" style={{ width: "100%" }}>
        <Radio.Group
          aria-label="制作选择"
          onChange={(event) =>
            updateSelection(event.target.value as ProductionSelectionStatus)
          }
          value={draft.selectionStatus}
        >
          <Radio value="PENDING">待确认</Radio>
          <Radio value="SELECTED">需要制作</Radio>
          <Radio value="NOT_SELECTED">不需要制作</Radio>
          <Radio value="INSUFFICIENT_DATA">资料不足</Radio>
        </Radio.Group>

        <Space wrap>
          {QUANTITY_FIELDS.map(([key, label]) => (
            <label key={key}>
              <Typography.Text>{label}数量</Typography.Text>
              <InputNumber
                aria-label={`${label}数量`}
                disabled={quantitiesDisabled}
                max={10}
                min={0}
                onChange={(value) =>
                  onChange({
                    ...draft,
                    quantities: {
                      ...draft.quantities,
                      [key]: typeof value === "number" ? value : 0,
                    },
                  })
                }
                precision={0}
                value={quantitiesDisabled ? 0 : draft.quantities[key]}
              />
            </label>
          ))}
        </Space>

        {draft.selectionStatus === "INSUFFICIENT_DATA" ? (
          <label>
            <Typography.Text>资料不足原因</Typography.Text>
            <Input.TextArea
              aria-label="资料不足原因"
              maxLength={500}
              onChange={(event) =>
                onChange(
                  createProductionDraft({
                    ...draft,
                    insufficientReason: event.target.value,
                  }),
                )
              }
              value={draft.insufficientReason ?? ""}
            />
          </label>
        ) : null}

        {validationMessages.map((message) => (
          <Alert key={message} title={message} showIcon type="warning" />
        ))}

        <Alert
          title="当前修改仅保存在本页内存中，服务端规则仍是最终权威。"
          showIcon
          type="info"
        />
      </Space>
    </Drawer>
  );
}
