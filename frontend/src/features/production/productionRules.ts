import type {
  DimensionEvidenceStatus,
  ImageQuantities,
  ProductionDraft,
} from "./types";

export const ZERO_IMAGE_QUANTITIES: ImageQuantities = {
  main: 0,
  scene: 0,
  benefit: 0,
  dimension: 0,
  usage: 0,
  package: 0,
  comparison: 0,
};

type DraftInput = {
  selectionStatus: ProductionDraft["selectionStatus"];
  quantities: ImageQuantities;
  insufficientReason: string | null;
};

type ValidationContext = {
  dimensionEvidenceStatus?: DimensionEvidenceStatus;
};

export function createProductionDraft(input: DraftInput): ProductionDraft {
  const isSelected = input.selectionStatus === "SELECTED";
  const isInsufficient = input.selectionStatus === "INSUFFICIENT_DATA";

  return {
    selectionStatus: input.selectionStatus,
    quantities: isSelected
      ? { ...input.quantities }
      : { ...ZERO_IMAGE_QUANTITIES },
    insufficientReason: isInsufficient
      ? (input.insufficientReason?.trim() ?? "")
      : null,
  };
}

export function validateProductionDraft(
  draft: ProductionDraft,
  context: ValidationContext = {},
): string[] {
  const errors: string[] = [];

  if (draft.selectionStatus === "SELECTED") {
    const quantities = Object.values(draft.quantities);
    if (quantities.some((quantity) => !Number.isInteger(quantity) || quantity < 0 || quantity > 10)) {
      errors.push("单类图片数量必须在 0 到 10 之间");
    }
    const total = quantities.reduce((sum, quantity) => sum + quantity, 0);
    if (total < 1 || total > 30) {
      errors.push("图片总数必须在 1 到 30 之间");
    }
    if (
      draft.quantities.dimension > 0 &&
      context.dimensionEvidenceStatus === "REVALIDATION_REQUIRED"
    ) {
      errors.push("尺寸图缺少当前证据，提交时仍将由服务端权威校验");
    }
  }

  if (
    draft.selectionStatus === "INSUFFICIENT_DATA" &&
    !(draft.insufficientReason ?? "").trim()
  ) {
    errors.push("资料不足原因不能为空");
  }

  return errors;
}
