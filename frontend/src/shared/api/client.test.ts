import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "./client";
import { ApiError } from "./errors";

type TestFetcher = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;

describe("ApiClient", () => {
  it("uses a same-origin relative path with credentials and does not parse a 204 body", async () => {
    const fetcher = vi.fn(async () => new Response(null, { status: 204 }));
    const client = new ApiClient(fetcher);

    const result = await client.request<void>("/api/v1/auth/logout", {
      method: "POST",
    });

    expect(result).toBeUndefined();
    expect(fetcher).toHaveBeenCalledWith(
      "/api/v1/auth/logout",
      expect.objectContaining({
        credentials: "include",
        method: "POST",
      }),
    );
  });

  it("serializes JSON without allowing callers to override included credentials", async () => {
    const fetcher = vi.fn<TestFetcher>(async () =>
      Response.json({
        account_id: "8f776865-fffb-466e-97b6-b710781e66c1",
        email: "owner@example.com",
        roles: ["operator"],
        capabilities: ["import:create"],
      }),
    );
    const client = new ApiClient(fetcher);

    await client.request("/api/v1/auth/login", {
      credentials: "omit",
      json: { email: "owner@example.com", password: "only-in-memory" },
      method: "POST",
    });

    const [, init] = fetcher.mock.calls[0];
    expect(init?.credentials).toBe("include");
    expect(new Headers(init?.headers).get("Content-Type")).toBe("application/json");
    expect(init?.body).toBe(
      JSON.stringify({ email: "owner@example.com", password: "only-in-memory" }),
    );
  });

  it("preserves a structured API error and its request id", async () => {
    const fetcher = vi.fn(async () =>
      Response.json(
        { code: "SESSION_INVALID", message: "会话无效或已过期" },
        {
          status: 401,
          headers: { "X-Request-ID": "request-auth-401" },
        },
      ),
    );
    const client = new ApiClient(fetcher);

    const error = await client.request("/api/v1/auth/me").catch((reason: unknown) => reason);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      code: "SESSION_INVALID",
      message: "会话无效或已过期",
      requestId: "request-auth-401",
      status: 401,
    });
  });

  it.each([
    "https://attacker.example/api",
    "//attacker.example/api",
    "/\\attacker.example/api",
    "/\n/attacker.example/api",
    "api/v1/auth/me",
  ])(
    "rejects a non-relative API path before sending it: %s",
    async (path) => {
      const fetcher = vi.fn();
      const client = new ApiClient(fetcher);

      await expect(client.request(path)).rejects.toThrow("API 路径必须是站内绝对路径");
      expect(fetcher).not.toHaveBeenCalled();
    },
  );
});
