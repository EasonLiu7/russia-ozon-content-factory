import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { PropsWithChildren } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuditDrawer } from "./AuditDrawer";
import type { AuditEventPage } from "./types";

const ENTITY_ID = "00000000-0000-0000-0000-000000000123";
const nativeGetComputedStyle = window.getComputedStyle.bind(window);

class ResizeObserverStub implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function matchMediaStub(query: string): MediaQueryList {
  return {
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(() => true),
  };
}

function jsonResponse(value: unknown, status = 200): Response {
  return Response.json(value, {
    headers: { "X-Request-ID": "response-request-id" },
    status,
  });
}

function auditPage(
  overrides: Partial<AuditEventPage> = {},
): AuditEventPage {
  return {
    items: [
      {
        id: "00000000-0000-0000-0000-000000000001",
        action: "production.config.updated",
        entity_type: "sku_production_config",
        entity_id: ENTITY_ID,
        request_id: "audit-request-001",
        before_digest: "a".repeat(64),
        after_digest: "b".repeat(64),
        context: {
          previous_selection_status: "PENDING",
          selection_status: "SELECTED",
          previous_version: 0,
          version: 1,
          quantities: {
            main: 1,
            scene: 2,
            object_key: "private/object.jpg",
          },
          quantities_cleared: false,
          object_key: "private/object.jpg",
          internal_exception: "stack trace",
          callback_url: "https://internal.example.test/private",
          unknown_payload: { secret: "must-not-render" },
        },
        created_at: "2026-07-27T09:00:00Z",
      },
    ],
    next_cursor: null,
    ...overrides,
  };
}

function renderDrawer(
  props: Partial<React.ComponentProps<typeof AuditDrawer>> = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { gcTime: Infinity, retry: false } },
  });
  const defaultProps: React.ComponentProps<typeof AuditDrawer> = {
    entityId: ENTITY_ID,
    entityLabel: "SKU 测试",
    entityType: "sku_production_config",
    onClose: vi.fn(),
    open: true,
  };

  function Wrapper({ children }: PropsWithChildren) {
    return (
      <QueryClientProvider client={queryClient}>
        {children}
      </QueryClientProvider>
    );
  }

  return {
    queryClient,
    ...render(<AuditDrawer {...defaultProps} {...props} />, {
      wrapper: Wrapper,
    }),
  };
}

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);
  vi.stubGlobal("matchMedia", vi.fn(matchMediaStub));
  vi.spyOn(window, "getComputedStyle").mockImplementation((element) =>
    nativeGetComputedStyle(element),
  );
});

describe("AuditDrawer", () => {
  it("does not query before opening and sends opaque cursors without interpreting them", async () => {
    const opaqueCursor = "opaque.+/cursor==";
    const requestedUrls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        requestedUrls.push(String(input));
        const url = new URL(String(input), "http://app.test");
        return jsonResponse(
          url.searchParams.has("cursor")
            ? auditPage({ items: [], next_cursor: null })
            : auditPage({ next_cursor: opaqueCursor }),
        );
      }),
    );
    const user = userEvent.setup();
    const view = renderDrawer({ open: false });

    expect(fetch).not.toHaveBeenCalled();
    view.rerender(
      <AuditDrawer
        entityId={ENTITY_ID}
        entityLabel="SKU 测试"
        entityType="sku_production_config"
        onClose={vi.fn()}
        open
      />,
    );
    expect(await screen.findByText("更新制作配置")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "下一页审计记录" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    const second = new URL(requestedUrls[1], "http://app.test");
    expect(second.pathname).toBe("/api/v1/audit-events");
    expect(second.searchParams.get("entity_type")).toBe(
      "sku_production_config",
    );
    expect(second.searchParams.get("entity_id")).toBe(ENTITY_ID);
    expect(second.searchParams.get("cursor")).toBe(opaqueCursor);
  });

  it("projects only explained allowlisted context and never renders raw or unknown values", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse(auditPage())));
    renderDrawer();

    expect(await screen.findByText("更新制作配置")).toBeInTheDocument();
    expect(screen.getByText("制作选择：待确认 → 需要制作")).toBeInTheDocument();
    expect(screen.getByText("配置版本：0 → 1")).toBeInTheDocument();
    expect(screen.getByText("主图：1")).toBeInTheDocument();
    expect(screen.getByText("场景图：2")).toBeInTheDocument();
    expect(screen.getByText("图片数量未被清空")).toBeInTheDocument();

    const rendered = document.body.textContent ?? "";
    for (const forbidden of [
      "object_key",
      "private/object.jpg",
      "internal_exception",
      "stack trace",
      "https://internal.example.test",
      "unknown_payload",
      "must-not-render",
      '{"previous_selection_status"',
    ]) {
      expect(rendered).not.toContain(forbidden);
    }
  });

  it("keeps digests collapsed by default, supports keyboard toggling, and copies request id", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse(auditPage())));
    const user = userEvent.setup();
    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    renderDrawer();

    expect(await screen.findByText("更新制作配置")).toBeInTheDocument();
    const digestToggle = screen.getByRole("button", { name: "展开内容摘要" });
    expect(digestToggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("a".repeat(64))).not.toBeInTheDocument();

    digestToggle.focus();
    await user.keyboard("{Enter}");
    expect(
      screen.getByRole("button", { name: "收起内容摘要" }),
    ).toHaveAttribute("aria-expanded", "true");
    expect(document.body.textContent).toContain("a".repeat(64));

    await user.keyboard(" ");
    expect(
      screen.getByRole("button", { name: "展开内容摘要" }),
    ).toHaveAttribute("aria-expanded", "false");

    await user.click(screen.getByRole("button", { name: "复制请求 ID" }));
    expect(writeText).toHaveBeenCalledWith("audit-request-001");
  });

  it("distinguishes an authorized empty page from capability denial without exposing backend text", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({ items: [], next_cursor: null }),
      )
      .mockResolvedValueOnce(
        jsonResponse(
          {
            code: "CAPABILITY_REQUIRED",
            message: "backend detail and https://internal.example.test",
          },
          403,
        ),
      );
    vi.stubGlobal("fetch", fetcher);
    const first = renderDrawer();

    expect(
      await screen.findByText("当前账号暂无可展示记录"),
    ).toBeInTheDocument();
    first.unmount();

    renderDrawer({ entityId: "00000000-0000-0000-0000-000000000456" });
    expect(await screen.findByText("当前账号无权查看审计记录")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("backend detail");
    expect(document.body.textContent).not.toContain("internal.example.test");
  });

  it("releases entity page queries and cursor state after close", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(auditPage({ next_cursor: "next-opaque" })),
      ),
    );
    const onClose = vi.fn();
    const user = userEvent.setup();
    const view = renderDrawer({ onClose });

    expect(await screen.findByText("更新制作配置")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "下一页审计记录" }));
    await waitFor(() =>
      expect(
        view.queryClient.getQueriesData({ queryKey: ["audit-events"] }).length,
      ).toBeGreaterThan(1),
    );

    await user.click(screen.getByRole("button", { name: "关闭" }));
    expect(onClose).toHaveBeenCalledOnce();
    view.rerender(
      <AuditDrawer
        entityId={ENTITY_ID}
        entityLabel="SKU 测试"
        entityType="sku_production_config"
        onClose={onClose}
        open={false}
      />,
    );
    await act(async () => undefined);
    expect(
      view.queryClient.getQueriesData({ queryKey: ["audit-events"] }),
    ).toHaveLength(0);
  });

  it("uses a safe Chinese fallback for unknown actions", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          auditPage({
            items: [
              {
                ...auditPage().items[0],
                action: "future.internal.action",
                context: { status: "https://must-not-render.example" },
              },
            ],
          }),
        ),
      ),
    );
    renderDrawer();

    expect(await screen.findByText("其他审计操作")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("future.internal.action");
    expect(document.body.textContent).not.toContain("must-not-render");
  });
});
