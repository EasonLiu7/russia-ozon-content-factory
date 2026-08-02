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

    const featureTree = screen.getByTestId("candidate-master-feature-tree");
    for (const name of [
      "候选商品工作区",
      "商品编辑、版本与合并",
      "可选加工能力",
      "标准商品主数据",
    ]) {
      expect(within(featureTree).getByRole("heading", { level: 3, name })).toBeInTheDocument();
    }

    const flow = screen.getByTestId("candidate-master-flow");
    for (const name of ["结果推送", "候选建档", "人工加工", "标准 SPU/SKU", "市场版本交接"]) {
      expect(within(flow).getByRole("heading", { level: 3, name })).toBeInTheDocument();
    }

    expect(
      screen.getByRole("heading", { level: 2, name: "候选商品页面结构与完整能力" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "标准商品编辑器与主数据契约" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "入口、API、状态、权限与交付矩阵" }),
    ).toBeInTheDocument();
    expect(screen.getByText("market-selection-014.candidates")).toBeInTheDocument();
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
    ]) {
      expect(screen.getByText(id)).toBeInTheDocument();
    }
    for (const heading of ["必须完整实现的能力", "关键状态", "关键权限", "异常与恢复", "对应验收场景"]) {
      expect(screen.getByRole("columnheader", { name: heading })).toBeInTheDocument();
    }
    for (const invalidId of [
      "candidate-product.tasks",
      "candidate-product.markets",
      "product-master.editor",
      "product-master.sources",
      "product-master.handoff",
    ]) {
      expect(screen.queryByText(invalidId)).not.toBeInTheDocument();
    }
    expect(screen.getAllByText("CandidateProduct").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("MasterProduct / MasterVariant").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("未执行不等于不合格")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "候选商品如何安全生成或关联标准 SPU/SKU" }),
    ).toBeInTheDocument();
    expect(screen.getByText("最低生成条件")).toBeInTheDocument();
    expect(screen.getByText("candidate_lifecycle：ACTIVE / ARCHIVED / MERGED；归档可恢复，MERGED 只保留墓碑和主记录引用")).toBeInTheDocument();
    expect(screen.getByText(/standard_relation_status：NONE \/ DRAFT_CREATED \/ LINKED \/ DETACHED/)).toBeInTheDocument();
    expect(screen.getByText(/action=CREATE_DRAFT/)).toBeInTheDocument();
    expect(screen.getByText(/action=LINK_EXISTING/)).toBeInTheDocument();
    expect(screen.getByText(/action=SPLIT_CREATE/)).toBeInTheDocument();
    expect(screen.getByText(/允许：商品专员；受控：选品负责人/)).toBeInTheDocument();
    expect(screen.getByText("展开统一端到端验收场景（E2E-01—E2E-38）")).toBeInTheDocument();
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
