import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "./client";
import { ApiError } from "./errors";

type TestFetcher = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;

describe("ApiClient", () => {
  it("injects resolved tenant headers into business requests but never auth requests", async () => {
    const fetcher = vi.fn<TestFetcher>(async () => Response.json({ ok: true }));
    const client = new ApiClient(fetcher);
    client.setTenantContext({
      organizationId: "00000000-0000-0000-0000-000000000101",
      businessSpaceId: "00000000-0000-0000-0000-000000000102",
    });

    await client.request("/api/v1/imports");
    await client.request("/api/v1/auth/me");

    const businessHeaders = new Headers(fetcher.mock.calls[0][1]?.headers);
    expect(businessHeaders.get("X-Organization-ID")).toBe(
      "00000000-0000-0000-0000-000000000101",
    );
    expect(businessHeaders.get("X-Business-Space-ID")).toBe(
      "00000000-0000-0000-0000-000000000102",
    );
    const authHeaders = new Headers(fetcher.mock.calls[1][1]?.headers);
    expect(authHeaders.has("X-Organization-ID")).toBe(false);
  });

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

  it("preserves only the numeric conflict version hint from a structured API error", async () => {
    const fetcher = vi.fn(async () =>
      Response.json(
        {
          code: "SKU_CONFIG_VERSION_CONFLICT",
          message: "SKU 制作配置版本已变化",
          current_version: 9,
          internal_url: "https://private/object-key",
        },
        {
          status: 409,
          headers: { "X-Request-ID": "request-conflict-409" },
        },
      ),
    );
    const client = new ApiClient(fetcher);

    const error = await client
      .request("/api/v1/skus/sku-1/production-config")
      .catch((reason: unknown) => reason);

    expect(error).toMatchObject({
      code: "SKU_CONFIG_VERSION_CONFLICT",
      currentVersion: 9,
      requestId: "request-conflict-409",
      status: 409,
    });
    expect(JSON.stringify(error)).not.toContain("private");
  });

  it.each([
    [400, "SKU_CONFIG_VERSION_CONFLICT"],
    [409, "SKU_CONFIG_QUANTITY_INVALID"],
  ])(
    "drops current_version outside an actual 409 version conflict: %s %s",
    async (status, code) => {
      const fetcher = vi.fn(async () =>
        Response.json(
          {
            code,
            message: "request rejected",
            current_version: 99,
          },
          { status },
        ),
      );
      const client = new ApiClient(fetcher);

      const error = await client
        .request("/api/v1/skus/sku-1/production-config")
        .catch((reason: unknown) => reason);

      expect(error).toMatchObject({
        code,
        currentVersion: null,
        status,
      });
    },
  );

  it("notifies exactly once for SESSION_INVALID and still rejects with the original ApiError when the handler fails", async () => {
    const fetcher = vi.fn(async () =>
      Response.json(
        { code: "SESSION_INVALID", message: "会话无效或已过期" },
        {
          status: 401,
          headers: { "X-Request-ID": "request-session-invalid" },
        },
      ),
    );
    const client = new ApiClient(fetcher);
    const handler = vi.fn(() => {
      throw new Error("navigation failed");
    });
    client.registerSessionInvalidHandler(handler);

    const error = await client.request("/api/v1/imports").catch((reason: unknown) => reason);

    expect(handler).toHaveBeenCalledTimes(1);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      code: "SESSION_INVALID",
      requestId: "request-session-invalid",
      status: 401,
    });
  });

  it.each([
    [401, "AUTHENTICATION_FAILED"],
    [403, "CAPABILITY_REQUIRED"],
  ])("does not notify for status %s with code %s", async (status, code) => {
    const fetcher = vi.fn(async () =>
      Response.json({ code, message: "request rejected" }, { status }),
    );
    const client = new ApiClient(fetcher);
    const handler = vi.fn();
    client.registerSessionInvalidHandler(handler);

    await expect(client.request("/api/v1/imports")).rejects.toBeInstanceOf(ApiError);

    expect(handler).not.toHaveBeenCalled();
  });

  it("unregisters only the active session-invalid handler", async () => {
    const fetcher = vi.fn(async () =>
      Response.json(
        { code: "SESSION_INVALID", message: "会话无效或已过期" },
        { status: 401 },
      ),
    );
    const client = new ApiClient(fetcher);
    const firstHandler = vi.fn();
    const secondHandler = vi.fn();
    const unregisterFirst = client.registerSessionInvalidHandler(firstHandler);
    const unregisterSecond = client.registerSessionInvalidHandler(secondHandler);

    unregisterFirst();
    await expect(client.request("/api/v1/imports")).rejects.toBeInstanceOf(ApiError);
    expect(firstHandler).not.toHaveBeenCalled();
    expect(secondHandler).toHaveBeenCalledTimes(1);

    unregisterSecond();
    await expect(client.request("/api/v1/imports")).rejects.toBeInstanceOf(ApiError);
    expect(secondHandler).toHaveBeenCalledTimes(1);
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
