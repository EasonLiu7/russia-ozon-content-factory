import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { PublicContentPage } from "./PublicContentPage";

describe("PublicContentPage", () => {
  it.each([
    ["features", "覆盖跨境商品运营的关键链路"],
    ["roadmap", "公开路线图"],
    ["privacy", "隐私政策"],
    ["terms", "服务条款"],
  ] as const)("renders the %s page without an API request", (page, heading) => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);

    render(
      <MemoryRouter>
        <PublicContentPage page={page} />
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: heading })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回首页" })).toHaveAttribute(
      "href",
      "/",
    );
    expect(fetcher).not.toHaveBeenCalled();
  });
});
