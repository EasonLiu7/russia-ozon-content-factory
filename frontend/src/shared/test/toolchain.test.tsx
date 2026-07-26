import { StyleProvider } from "@ant-design/cssinjs";
import { Button } from "antd";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import { BrowserRouter, useLocation } from "react-router-dom";
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { cn } from "@/shared/lib/cn";
import { renderWithAppProviders, screen } from "@/shared/test/render";

function ToolchainAction() {
  const location = useLocation();
  const readiness = useQuery({
    queryKey: ["toolchain-readiness"],
    queryFn: async () => "ready",
  });

  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
      <Button
        className={cn(
          "toolchain-action sr-only",
          "not-sr-only",
          location.pathname === "/" && "is-root",
        )}
      >
        {readiness.data === "ready" ? "创建导入" : "正在加载"}
      </Button>
    </motion.div>
  );
}

describe("frontend toolchain", () => {
  it("keeps the Chinese import action accessible when providers render together", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    renderWithAppProviders(
      <StyleProvider>
        <QueryClientProvider client={queryClient}>
          <ToolchainAction />
        </QueryClientProvider>
      </StyleProvider>,
    );

    const button = await screen.findByRole("button", { name: "创建导入" });

    expect(button).toHaveClass("not-sr-only", "is-root");
    expect(button).not.toHaveClass("sr-only");
  });

  it("keeps the Chinese import action accessible through the browser router DOM path", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <BrowserRouter>
        <StyleProvider>
          <QueryClientProvider client={queryClient}>
            <ToolchainAction />
          </QueryClientProvider>
        </StyleProvider>
      </BrowserRouter>,
    );

    expect(await screen.findByRole("button", { name: "创建导入" })).toBeTruthy();
  });
});
