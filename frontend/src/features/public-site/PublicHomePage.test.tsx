import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { PublicHomePage } from "./PublicHomePage";

describe("PublicHomePage", () => {
  it("explains the cross-border ERP value and keeps public browsing API-free", () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);

    render(
      <MemoryRouter>
        <PublicHomePage
          buildInfo={{
            channel: "beta",
            gitSha: "1234567890abcdef",
            version: "0.2.0",
          }}
          workspaceOrigin="https://app.example.test"
        />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", {
        name: "把跨境商品运营，从重复劳动变成可控流水线",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("采集与供应链")).toBeInTheDocument();
    expect(screen.getByText("商品与智能内容")).toBeInTheDocument();
    expect(screen.getByText("多平台刊登与运营")).toBeInTheDocument();
    expect(screen.getByText("自动化与经营洞察")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "查看产品能力" }),
    ).toHaveAttribute("href", "/features");
    expect(
      screen.getByRole("link", { name: "进入受邀工作台" }),
    ).toHaveAttribute(
      "href",
      "https://app.example.test/login?returnTo=%2Fworkspace%2Fimports",
    );
    expect(screen.getByText("beta · v0.2.0 · 1234567890ab")).toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("renders the public legal and roadmap navigation", () => {
    render(
      <MemoryRouter>
        <PublicHomePage />
      </MemoryRouter>,
    );

    expect(screen.getByRole("link", { name: "路线图" })).toHaveAttribute(
      "href",
      "/roadmap",
    );
    expect(screen.getByRole("link", { name: "隐私政策" })).toHaveAttribute(
      "href",
      "/privacy",
    );
    expect(screen.getByRole("link", { name: "服务条款" })).toHaveAttribute(
      "href",
      "/terms",
    );
  });
});
