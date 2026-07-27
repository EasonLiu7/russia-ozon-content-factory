import { describe, expect, it } from "vitest";

import {
  createProductionDraft,
  validateProductionDraft,
} from "./productionRules";

describe("production draft rules", () => {
  it("forces every non-selected image quantity to zero", () => {
    const draft = createProductionDraft({
      selectionStatus: "NOT_SELECTED",
      quantities: {
        main: 3,
        scene: 2,
        benefit: 1,
        dimension: 1,
        usage: 1,
        package: 1,
        comparison: 1,
      },
      insufficientReason: "should be cleared",
    });

    expect(draft.quantities).toEqual({
      main: 0,
      scene: 0,
      benefit: 0,
      dimension: 0,
      usage: 0,
      package: 0,
      comparison: 0,
    });
    expect(draft.insufficientReason).toBeNull();
  });

  it.each([
    ["below the total minimum", { main: 0 }, "图片总数必须在 1 到 30 之间"],
    ["above one category maximum", { main: 11 }, "单类图片数量必须在 0 到 10 之间"],
    [
      "above the total maximum",
      { main: 10, scene: 10, benefit: 10, dimension: 1 },
      "图片总数必须在 1 到 30 之间",
    ],
  ])("rejects selected drafts %s", (_name, overrides, expectedMessage) => {
    const draft = createProductionDraft({
      selectionStatus: "SELECTED",
      quantities: {
        ...{
          main: 1,
          scene: 0,
          benefit: 0,
          dimension: 0,
          usage: 0,
          package: 0,
          comparison: 0,
        },
        ...overrides,
      },
      insufficientReason: null,
    });

    expect(validateProductionDraft(draft)).toContain(expectedMessage);
  });

  it("requires and normalizes a trimmed insufficient-data reason", () => {
    const invalidDraft = createProductionDraft({
      selectionStatus: "INSUFFICIENT_DATA",
      quantities: {
        main: 0,
        scene: 0,
        benefit: 0,
        dimension: 0,
        usage: 0,
        package: 0,
        comparison: 0,
      },
      insufficientReason: "   ",
    });
    const validDraft = createProductionDraft({
      ...invalidDraft,
      insufficientReason: "  缺少清晰的包装图片  ",
    });

    expect(validateProductionDraft(invalidDraft)).toContain(
      "资料不足原因不能为空",
    );
    expect(validDraft.insufficientReason).toBe("缺少清晰的包装图片");
    expect(validateProductionDraft(validDraft)).toEqual([]);
  });

  it("warns instead of claiming authority when dimension evidence must be revalidated", () => {
    const draft = createProductionDraft({
      selectionStatus: "SELECTED",
      quantities: {
        main: 1,
        scene: 0,
        benefit: 0,
        dimension: 1,
        usage: 0,
        package: 0,
        comparison: 0,
      },
      insufficientReason: null,
    });

    expect(
      validateProductionDraft(draft, {
        dimensionEvidenceStatus: "REVALIDATION_REQUIRED",
      }),
    ).toContain("尺寸图缺少当前证据，提交时仍将由服务端权威校验");
  });
});
