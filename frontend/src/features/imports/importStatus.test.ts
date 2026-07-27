import { describe, expect, it } from "vitest";

import type { ImportJobListItem } from "./api";
import {
  formatImportFailure,
  getImportRefetchInterval,
  IMPORT_FAST_POLL_WINDOW_MS,
} from "./importStatus";

function failedItem(
  overrides: Partial<ImportJobListItem> = {},
): ImportJobListItem {
  return {
    id: "00000000-0000-0000-0000-000000000999",
    status: "FAILED_BLOCKED",
    supplier_product_id: "supplier-1",
    title_zh: "测试商品",
    declared_asset_count: 1,
    declared_sku_count: 1,
    snapshot_id: null,
    source_product_id: null,
    retry_count: 0,
    next_retry_at: null,
    error_code: "UNKNOWN_INTERNAL_FAILURE",
    last_error_request_id: null,
    created_at: "2026-07-27T00:00:00Z",
    updated_at: "2026-07-27T00:00:00Z",
    ...overrides,
  };
}

describe("getImportRefetchInterval", () => {
  it("polls every two seconds initially and backs off to five seconds", () => {
    expect(getImportRefetchInterval(["QUEUED"], 0)).toBe(2_000);
    expect(
      getImportRefetchInterval(
        ["VALIDATING", "SPLITTING_SKUS"],
        IMPORT_FAST_POLL_WINDOW_MS - 1,
      ),
    ).toBe(2_000);
    expect(
      getImportRefetchInterval(
        ["FAILED_RETRYABLE"],
        IMPORT_FAST_POLL_WINDOW_MS,
      ),
    ).toBe(5_000);
  });

  it("stops only when every visible task is terminal", () => {
    expect(getImportRefetchInterval(["SUCCEEDED"], 0)).toBe(false);
    expect(getImportRefetchInterval(["FAILED_BLOCKED"], 0)).toBe(false);
    expect(
      getImportRefetchInterval(["SUCCEEDED", "FAILED_RETRYABLE"], 60_000),
    ).toBe(5_000);
  });
});

describe("formatImportFailure", () => {
  it("maps known failures to Chinese while preserving the request id", () => {
    expect(
      formatImportFailure(
        failedItem({
          error_code: "DATABASE_TEMPORARILY_UNAVAILABLE",
          last_error_request_id: "request-safe-123",
          status: "FAILED_RETRYABLE",
        }),
      ),
    ).toEqual({
      message: "服务暂时不可用，系统正在自动重试",
      reference: "请求 ID：request-safe-123",
    });
  });

  it("uses the request id for unknown failures without exposing internals", () => {
    const formatted = formatImportFailure(
      failedItem({
        error_code: "stack SQL https://storage/object-key",
        last_error_request_id: "request-safe-456",
      }),
    );

    expect(formatted).toEqual({
      message: "导入任务遇到未识别错误",
      reference: "请求 ID：request-safe-456",
    });
    expect(JSON.stringify(formatted)).not.toMatch(
      /stack|SQL|https:\/\/|object-key/u,
    );
  });

  it("falls back to the task id and support guidance when no request id exists", () => {
    expect(formatImportFailure(failedItem())).toEqual({
      message: "导入任务遇到未识别错误",
      reference:
        "任务 ID：00000000-0000-0000-0000-000000000999，请联系技术支持",
    });
  });
});
