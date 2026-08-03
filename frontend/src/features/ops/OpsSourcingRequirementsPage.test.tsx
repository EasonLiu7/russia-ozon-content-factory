import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { OpsSourcingRequirementsPage } from "./OpsSourcingRequirementsPage";

describe("OpsSourcingRequirementsPage", () => {
  it("presents the complete sourcing product requirement as an implementation truth", () => {
    render(<OpsSourcingRequirementsPage />);

    expect(
      screen.getByRole("heading", {
        level: 1,
        name: "选品与采集：完整产品与开发需求",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("PRD-SELECTION-SOURCING-002")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "本轮双入口商品生产链改造" }),
    ).toBeInTheDocument();
    expect(screen.getByText("链接采集 → 认领 → 智能编辑 → 发布")).toBeInTheDocument();
    expect(screen.getByText("选品器 → 认领 → 智能编辑 → 发布")).toBeInTheDocument();
    expect(screen.getByText("进阶工具不再是主流程必经页")).toBeInTheDocument();
    expect(screen.getByText(/选品结果认领后与链接采集共用同一套商品主数据/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "协作者应当在哪里看到什么" })).toBeInTheDocument();
    expect(screen.getByText("POST /api/v1/selection/results/:id/claim")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "官网信息架构" }),
    ).toHaveAttribute("href", "#navigation-architecture");
    expect(screen.getByTestId("ops-navigation-architecture")).toBeInTheDocument();

    const featureTree = screen.getByTestId("selection-sourcing-feature-tree");
    for (const name of [
      "选品项目与选品器",
      "运行、机会信号与结果池",
      "货源采集与来源商品",
      "保留、清理与候选交接",
    ]) {
      expect(within(featureTree).getByRole("heading", { level: 3, name })).toBeInTheDocument();
    }

    const methodMatrix = screen.getByTestId("selection-method-matrix");
    for (const name of [
      "类目机会",
      "关键词需求",
      "热销复制与差异化",
      "价格带空缺",
      "新品与趋势",
      "差评痛点",
      "低竞争高需求",
      "利润反推",
      "物流友好型",
      "供应商稳定性",
      "跨平台价差",
      "店铺经营数据扩品",
    ]) {
      expect(within(methodMatrix).getByText(name)).toBeInTheDocument();
    }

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
    expect(screen.getAllByText(/待人工接管/).length).toBeGreaterThan(0);
    expect(screen.getByText("不得静默覆盖标准商品")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "选品能力必须形成经营闭环" }),
    ).toBeInTheDocument();
    const selectionCapabilities = screen.getByTestId("selection-capabilities");
    for (const name of [
      "市场机会中心",
      "关键词与类目机会库",
      "商品结果池与候选交接",
      "可解释评分引擎",
      "单品经济模型与选品门禁",
      "下游反馈引用：小批量测试",
      "下游反馈引用：商品刊登优化",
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
    expect(
      screen.getByRole("heading", { level: 2, name: "入口、对象与最终交付矩阵" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("market-selection-014").length).toBeGreaterThan(0);
    for (const section of ["选品项目库", "选品器", "运行中心", "机会信号与商品结果"]) {
      expect(screen.getByText(`同页功能区：${section}`)).toBeInTheDocument();
    }
    for (const fakeId of [
      "market-selection-014.projects",
      "market-selection-014.designer",
      "market-selection-014.runs",
      "market-selection-014.results",
    ]) {
      expect(screen.queryByText(fakeId)).not.toBeInTheDocument();
    }
    for (const fakeRoute of [
      "/selection/projects/:projectId/designer",
      "/selection/runs",
      "/selection/results",
    ]) {
      expect(screen.queryByText(fakeRoute)).not.toBeInTheDocument();
    }
    for (const id of [
      "market-selection-011",
      "market-selection-012",
      "market-selection-013",
      "market-selection-015",
      "source-hub-017",
      "source-hub-018",
      "source-hub-019",
      "source-hub-020",
      "source-hub-021",
      "source-hub-022",
      "source-collection-tasks",
      "owned-product-import",
    ]) {
      expect(screen.getAllByText(id).length).toBeGreaterThan(0);
    }
    expect(screen.getAllByText("source-hub-016").length).toBeGreaterThan(0);
    expect(screen.getAllByText("产品 → 主入口 → 选品项目与机会池").length).toBeGreaterThan(0);
    for (const route of ["/sourcing/intake", "/sourcing/adapter", "/sourcing/rules", "/sourcing/tasks", "/imports"]) {
      expect(screen.getAllByText(route).length).toBeGreaterThan(0);
    }
    const deliveryContract = document.getElementById("contracts");
    expect(deliveryContract).not.toBeNull();
    expect(deliveryContract?.querySelector(".gx-ops-requirements__matrix--contract")).toBeNull();
    const deliveryCards = deliveryContract?.querySelectorAll<HTMLElement>("[data-delivery-contract]") ?? [];
    expect(deliveryCards.length).toBeGreaterThan(0);
    const firstDeliveryCard = deliveryCards[0];
    for (const heading of ["核心业务对象", "接口资源族", "关键状态", "关键权限", "异常与恢复", "对应验收场景"]) {
      expect(within(firstDeliveryCard).getByText(heading)).toBeInTheDocument();
    }
    expect(within(firstDeliveryCard).getByText("完成后的最终结果")).toBeInTheDocument();
    expect(screen.getAllByText(/机会信号 → 选品商品结果 → 候选商品/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/采集发现结果 → 来源商品 → 候选商品/).length).toBeGreaterThan(0);
    expect(
      screen.getByText("轻量结果不会直接创建候选商品、标准商品或人工智能任务"),
    ).toBeInTheDocument();
    expect(within(featureTree).queryByText(/SelectionProject|SelectionRun|OpportunitySignal|SourceProduct|CandidateHandoff/)).not.toBeInTheDocument();
    expect(within(entrances).queryByText(/DiscoveryResult|SourceProduct|CandidateProduct|OwnedSourceProduct/)).not.toBeInTheDocument();
    const businessFlow = screen.getByTestId("selection-sourcing-flow");
    expect(within(businessFlow).queryByText(/MarketListing|SourceProduct/)).not.toBeInTheDocument();
    const scenarioCatalog = document.querySelector(".gx-ops-requirements__scenario-catalog");
    expect(scenarioCatalog).toHaveTextContent("全部满足或任一满足");
    expect(scenarioCatalog).toHaveTextContent("刊登预检或正式刊登");
    expect(scenarioCatalog).toHaveTextContent("机会信号");
    expect(scenarioCatalog).not.toHaveTextContent(/OpportunitySignal|source-hub-|market-selection-|Dry-run/);
    expect(screen.getByText("展开统一端到端验收场景（场景 01—38）")).toBeInTheDocument();
    expect(screen.queryByText(/^E2E-/)).not.toBeInTheDocument();
    const references = document.querySelectorAll<HTMLElement>("[data-scenario-reference]");
    expect(references.length).toBeGreaterThan(0);
    for (const reference of references) {
      expect(document.getElementById(`scenario-${reference.dataset.scenarioReference}`)).toBeInTheDocument();
    }
    expect(
      screen.getByRole("link", { name: "继续阅读候选商品与标准商品需求" }),
    ).toHaveAttribute("href", "/ops/product-requirements/candidate-products");
    expect(screen.getByText("所需能力与数据范围")).toBeInTheDocument();
    expect(screen.getByText(/岗位名称只作为可编辑权限预设示例/)).toBeInTheDocument();
  });
});
