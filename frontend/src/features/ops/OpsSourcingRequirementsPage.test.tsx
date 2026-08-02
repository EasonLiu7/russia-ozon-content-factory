import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { OpsSourcingRequirementsPage } from "./OpsSourcingRequirementsPage";

describe("OpsSourcingRequirementsPage", () => {
  it("presents the complete sourcing product requirement as an implementation truth", () => {
    render(<OpsSourcingRequirementsPage />);

    expect(
      screen.getByRole("heading", {
        level: 1,
        name: "货源采集：产品功能与开发需求",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("PRD-SOURCING-001")).toBeInTheDocument();

    const entrances = screen.getByTestId("collection-entrances");
    for (const name of [
      "单商品采集",
      "批量链接采集",
      "关键词、类目与店铺采集",
      "自动采集策略",
      "自有供应链导入",
    ]) {
      expect(within(entrances).getByText(name)).toBeInTheDocument();
    }

    expect(screen.getByText("不可篡改的采集证据")).toBeInTheDocument();
    expect(screen.getByText("可修订的当前来源商品")).toBeInTheDocument();
    expect(screen.getByText("可运营的标准商品与市场版本")).toBeInTheDocument();
    expect(screen.getByText("待人工接管")).toBeInTheDocument();
    expect(screen.getByText("不得静默覆盖标准商品")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "完成标准与验收场景" }),
    ).toBeInTheDocument();
  });
});
