import { theme } from "antd";
import { describe, expect, it } from "vitest";

import { APP_THEME } from "./theme";

function hasCssVariable(value: unknown): boolean {
  if (typeof value === "string") {
    return value.includes("var(");
  }
  if (Array.isArray(value)) {
    return value.some(hasCssVariable);
  }
  if (value && typeof value === "object") {
    return Object.values(value).some(hasCssVariable);
  }
  return false;
}

describe("APP_THEME", () => {
  it("uses concrete colors for Ant Design algorithms and keeps table colors light", () => {
    expect(hasCssVariable(APP_THEME.token)).toBe(false);
    expect(hasCssVariable(APP_THEME.components)).toBe(false);

    const designToken = theme.getDesignToken(APP_THEME);
    expect(designToken.colorPrimary).toBe("#e9472d");
    expect(designToken.colorBgContainer).toBe("#ffffff");
    expect(designToken.colorBgLayout).toBe("#e8edf2");
    expect(designToken.colorText).toBe("#142033");
    expect(designToken.colorBorder).toBe("#d0d8e2");
    expect(designToken.colorText).not.toBe("#000000");
    expect(designToken.colorBgContainer).not.toBe("#000000");

    expect(APP_THEME.components?.Table).toMatchObject({
      borderColor: "#d0d8e2",
      headerBg: "#f3f6f8",
      headerColor: "#26354a",
      headerSplitColor: "#d0d8e2",
      rowHoverBg: "#fff4ef",
    });
    expect(APP_THEME.components?.Layout).toMatchObject({
      siderBg: "#edf1f5",
    });
  });
});
