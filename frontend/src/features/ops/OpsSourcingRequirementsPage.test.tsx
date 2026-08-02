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
      screen.getByRole("heading", { level: 2, name: "选品能力必须形成经营闭环" }),
    ).toBeInTheDocument();
    const selectionCapabilities = screen.getByTestId("selection-capabilities");
    for (const name of [
      "市场机会中心",
      "关键词与类目机会库",
      "候选商品池",
      "可解释评分引擎",
      "单品经济模型与选品门禁",
      "小批量测试管理",
      "Listing 优化闭环",
    ]) {
      expect(within(selectionCapabilities).getByRole("heading", { level: 3, name })).toBeInTheDocument();
    }
    expect(
      screen.getByRole("heading", { level: 2, name: "采集数据必须覆盖市场、经营与供应端" }),
    ).toBeInTheDocument();
    for (const name of ["Ozon 市场端", "Ozon 店铺经营端", "1688 货源端", "派生指标层"]) {
      expect(screen.getByRole("heading", { level: 3, name })).toBeInTheDocument();
    }
    expect(screen.getByText("采集任务筛选条件")).toBeInTheDocument();
    expect(screen.getByText("落地优先级")).toBeInTheDocument();
    expect(screen.getAllByText("自动计算分与人工修正分必须分开显示")).toHaveLength(2);
    expect(
      screen.getByRole("heading", { level: 2, name: "完成标准与验收场景" }),
    ).toBeInTheDocument();
  });
});
