import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CapabilityStatusPage } from "./CapabilityStatusPage";

describe("CapabilityStatusPage", () => {
  it("describes a planned capability without offering or sending a write", () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);

    render(
      <MemoryRouter>
        <CapabilityStatusPage capabilityId="orders" />
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: "订单中心" })).toBeInTheDocument();
    expect(screen.getByText("规划中")).toBeInTheDocument();
    expect(screen.getByText(/依赖阶段/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });
});
