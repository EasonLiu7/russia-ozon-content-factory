import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { OpsOfficialWebsiteEntryReference } from "./OpsOfficialWebsiteEntryReference";

describe("OpsOfficialWebsiteEntryReference", () => {
  it("projects one official website entry without inventing a sub-route", () => {
    render(
      <OpsOfficialWebsiteEntryReference
        capabilityId="market-selection-014"
        samePageSection="选品器"
      />,
    );

    expect(screen.getByText("产品 → 主入口 → 选品项目与机会池")).toBeInTheDocument();
    expect(screen.getByText("market-selection-014")).toBeInTheDocument();
    expect(screen.getByText("/selection/projects")).toBeInTheDocument();
    expect(screen.getByText("同页功能区：选品器")).toBeInTheDocument();
    expect(screen.getByText(/部分实现 · 已开放/)).toBeInTheDocument();
    expect(screen.queryByText("/selection/projects/:projectId/designer")).not.toBeInTheDocument();
  });

  it("fails loudly when an OPS contract references an unknown capability", () => {
    expect(() =>
      render(<OpsOfficialWebsiteEntryReference capabilityId="fake-entry" />),
    ).toThrow(/不存在于官网能力真源/);
  });
});
