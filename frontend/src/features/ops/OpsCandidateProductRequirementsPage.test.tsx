import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import { OpsCandidateProductRequirementsPage } from "./OpsCandidateProductRequirementsPage";

describe("OpsCandidateProductRequirementsPage", () => {
  it("turns candidate and master product requirements into a developer-readable delivery contract", () => {
    render(
      <MemoryRouter>
        <OpsCandidateProductRequirementsPage />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", {
        level: 1,
        name: "候选商品与标准商品：完整产品与开发需求",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("PRD-SELECTION-SOURCING-002 · 第 14—18 章")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "本轮双入口商品生产链改造" }),
    ).toBeInTheDocument();
    expect(screen.getByText("链接采集 → 认领 → 智能编辑 → 发布")).toBeInTheDocument();
    expect(screen.getByText("选品器 → 认领 → 智能编辑 → 发布")).toBeInTheDocument();
    expect(screen.getByText("原来的使用方式")).toBeInTheDocument();
    expect(screen.getByText("改造后的使用方式")).toBeInTheDocument();
    expect(screen.getByText(/真实 Ozon 写入仍未开放/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "协作者应当在哪里看到什么" })).toBeInTheDocument();
    expect(screen.getAllByText("产品 → 主入口 → 商品工作台").length).toBeGreaterThan(0);
    expect(
      screen.getByRole("link", { name: "官网信息架构" }),
    ).toHaveAttribute("href", "#navigation-architecture");
    expect(screen.getByTestId("ops-navigation-architecture")).toBeInTheDocument();

    const featureTree = screen.getByTestId("candidate-master-feature-tree");
    for (const name of [
      "候选商品工作区",
      "商品编辑、版本与合并",
      "可选加工能力",
      "标准商品主数据",
    ]) {
      expect(within(featureTree).getByRole("heading", { level: 3, name })).toBeInTheDocument();
    }
    expect(within(featureTree).queryByText(/CandidateProduct|CandidateTask|MasterProduct|MasterVariant/)).not.toBeInTheDocument();

    const flow = screen.getByTestId("candidate-master-flow");
    for (const name of ["结果推送", "候选建档", "人工加工", "标准商品主数据", "市场版本交接"]) {
      expect(within(flow).getByRole("heading", { level: 3, name })).toBeInTheDocument();
    }

    expect(
      screen.getByRole("heading", { level: 2, name: "候选商品页面结构与完整能力" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "标准商品编辑器与主数据契约" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "入口、接口、状态、权限与交付矩阵" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("market-selection-014.candidates")).not.toBeInTheDocument();
    expect(screen.getAllByText("product-hub-033").length).toBeGreaterThan(0);
    expect(screen.getAllByText("/products/intake").length).toBeGreaterThan(0);
    for (const id of [
      "product-hub-032",
      "product-hub-033",
      "product-hub-035",
      "product-hub-036",
      "product-hub-040",
      "content-ai-042",
      "content-ai-044",
      "pricing-profit-059",
      "pricing-profit-060",
      "content-ai-048",
      "listing-online-products-061",
      "listing-online-products-063",
    ]) {
      expect(screen.getAllByText(id).length).toBeGreaterThan(0);
    }
    const deliveryContract = document.getElementById("candidate-contract");
    expect(deliveryContract).not.toBeNull();
    expect(deliveryContract?.querySelector(".gx-ops-requirements__matrix--contract")).toBeNull();
    const deliveryCards = deliveryContract?.querySelectorAll<HTMLElement>("[data-delivery-contract]") ?? [];
    expect(deliveryCards.length).toBeGreaterThan(0);
    const firstDeliveryCard = deliveryCards[0];
    for (const heading of ["核心业务对象", "接口资源族", "关键状态", "关键权限", "异常与恢复", "对应验收场景"]) {
      expect(within(firstDeliveryCard).getByText(heading)).toBeInTheDocument();
    }
    expect(within(firstDeliveryCard).getByText("完成后的最终结果")).toBeInTheDocument();
    for (const invalidId of [
      "candidate-product.tasks",
      "candidate-product.markets",
      "product-master.editor",
      "product-master.sources",
      "product-master.handoff",
    ]) {
      expect(screen.queryByText(invalidId)).not.toBeInTheDocument();
    }
    expect(screen.getByText("CandidateProduct / CandidateMarketIntent")).toBeInTheDocument();
    expect(screen.getByText("MasterProduct / MasterVariant")).toBeInTheDocument();
    expect(screen.getByText("未执行不等于不合格")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "候选商品如何安全生成或关联标准商品主数据" }),
    ).toBeInTheDocument();
    expect(screen.getByText("最低生成条件")).toBeInTheDocument();
    expect(screen.getByText("候选生命周期：有效、已归档、已合并；归档可恢复，合并后只保留墓碑和主记录引用")).toBeInTheDocument();
    expect(screen.getByText("标准商品关系：无关联、已创建草稿、已关联、已解除；当前关系与关系历史分开保存")).toBeInTheDocument();
    expect(screen.getByText(/action=CREATE_DRAFT/)).toBeInTheDocument();
    expect(screen.getByText(/action=LINK_EXISTING/)).toBeInTheDocument();
    expect(screen.getByText(/action=SPLIT_CREATE/)).toBeInTheDocument();
    expect(screen.getByText(/product\.master\.write、product\.relation\.write/)).toBeInTheDocument();
    expect(screen.getByText(/真正进入平台刊登预检或正式刊登时/)).toBeInTheDocument();
    expect(screen.getByText("10 · 完成定义")).toBeInTheDocument();
    expect(screen.getByText("所需能力与数据范围")).toBeInTheDocument();
    expect(screen.getByText(/岗位名称只作为可编辑权限预设示例/)).toBeInTheDocument();
    expect(screen.getByText("展开统一端到端验收场景（场景 01—38）")).toBeInTheDocument();
    expect(screen.queryByText(/^E2E-/)).not.toBeInTheDocument();
    const references = document.querySelectorAll<HTMLElement>("[data-scenario-reference]");
    expect(references.length).toBeGreaterThan(0);
    for (const reference of references) {
      expect(document.getElementById(`scenario-${reference.dataset.scenarioReference}`)).toBeInTheDocument();
    }
    expect(
      screen.getByRole("link", { name: "返回选品与采集需求" }),
    ).toHaveAttribute("href", "/ops/product-requirements/sourcing");
  });
});
