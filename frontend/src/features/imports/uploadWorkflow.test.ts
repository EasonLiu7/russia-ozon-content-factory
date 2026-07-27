import { QueryClient } from "@tanstack/react-query";
import {
  beforeEach,
  describe,
  expect,
  expectTypeOf,
  test,
  vi,
} from "vitest";

import { apiClient } from "@/shared/api/client";
import type {
  ImportFilesPreflightResult,
  ImportManifestCandidate,
} from "./types";
import {
  confirmImport,
  confirmUploadBatch,
  createImport,
  createUploadBatch,
  getImport,
  refreshUploadBatch,
  type ImportJobResponse,
  type ImportJobStatus,
  type UploadBatchItemStatus,
  type UploadBatchItemResult,
  type UploadBatchResponse,
  type UploadBatchStatus,
} from "./api";
import { importQueryKeys } from "./queryKeys";
import {
  runImportUploadWorkflow,
  type ImportUploadWorkflowServices,
  type ImportUploadWorkflowSnapshot,
} from "./uploadWorkflow";

vi.mock("@/shared/api/client", () => ({
  apiClient: {
    request: vi.fn(),
  },
}));

const mockedRequest = vi.mocked(apiClient.request);
const manifest = {
  schema_version: "1.1",
  source: {},
  product: {},
  skus: [{ attributes: [], asset_client_ids: ["asset-1"] }],
  assets: [],
} satisfies ImportManifestCandidate;

function file(name: string, contents: string): File {
  return new File([contents], name, { type: "image/png" });
}

function preflightResult(count = 1): ImportFilesPreflightResult {
  const items = Array.from({ length: count }, (_, index) => {
    const clientNumber = index + 1;
    const selectedFile = file(`asset-${clientNumber}.png`, `image-${clientNumber}`);
    return {
      clientId: `asset-${clientNumber}`,
      file: selectedFile,
      sha256: `${clientNumber}`.repeat(64),
    };
  });
  return {
    items,
    totalBytes: items.reduce((total, item) => total + item.file.size, 0),
  };
}

function uploadBatch(
  count = 1,
  suffix = "initial",
  clientIds?: readonly string[],
): UploadBatchResponse {
  const ids =
    clientIds ?? Array.from({ length: count }, (_, index) => `asset-${index + 1}`);
  return {
    batch_id: "11111111-1111-4111-8111-111111111111",
    snapshot_id: "22222222-2222-4222-8222-222222222222",
    status: "open",
    cleanup_after: "2026-07-27T12:00:00Z",
    items: ids.map((clientId) => ({
      client_id: clientId,
      object_key: `private/${clientId}/${suffix}`,
      checksum_sha256_base64: "private-checksum",
      status: "pending",
      upload_url: `https://storage.example.invalid/${clientId}?X-Amz-Signature=${suffix}`,
      required_headers: {
        "Content-Type": "image/png",
        "x-amz-checksum-sha256": "private-checksum",
        "If-None-Match": "*",
        "Content-Length": "must-never-be-forwarded",
        "X-Internal-Header": "must-never-be-forwarded",
      },
      expires_at: "2026-07-27T11:00:00Z",
    })),
  };
}

function confirmedUploadBatch(count = 1): UploadBatchResponse {
  const batch = uploadBatch(count);
  return {
    ...batch,
    status: "confirmed",
    items: batch.items.map(
      ({ upload_url, required_headers, expires_at, ...item }) => ({
        ...item,
        status: "confirmed",
        result: "confirmed",
      }),
    ),
  };
}

function importJob(status: ImportJobStatus = "UPLOADING"): ImportJobResponse {
  return {
    id: "33333333-3333-4333-8333-333333333333",
    status,
    status_url: "/api/v1/imports/33333333-3333-4333-8333-333333333333",
    retry_count: 0,
    created_at: "2026-07-27T10:00:00Z",
    updated_at: "2026-07-27T10:00:00Z",
  };
}

function services(
  overrides: Partial<ImportUploadWorkflowServices> = {},
): ImportUploadWorkflowServices {
  return {
    createUploadBatch: vi.fn(async () => uploadBatch()),
    refreshUploadBatch: vi.fn(async () => uploadBatch()),
    confirmUploadBatch: vi.fn(async () => confirmedUploadBatch()),
    createImport: vi.fn(async () => importJob()),
    confirmImport: vi.fn(async () => importJob("QUEUED")),
    getImport: vi.fn(async () => importJob("QUEUED")),
    ...overrides,
  };
}

describe("imports API", () => {
  beforeEach(() => {
    mockedRequest.mockReset();
  });

  test("maps upload and import actions to same-origin endpoints without query caching secrets", async () => {
    const batch = uploadBatch();
    const job = importJob();
    mockedRequest
      .mockResolvedValueOnce(batch)
      .mockResolvedValueOnce(batch)
      .mockResolvedValueOnce(batch)
      .mockResolvedValueOnce(job)
      .mockResolvedValueOnce(job)
      .mockResolvedValueOnce(job);

    await createUploadBatch({
      supplierProductId: "16881234",
      items: [
        {
          clientId: "asset-1",
          filename: "asset-1.png",
          contentType: "image/png",
          byteSize: 7,
          sha256: "1".repeat(64),
        },
      ],
      idempotencyKey: "upload-key",
    });
    await refreshUploadBatch({
      batchId: batch.batch_id,
      clientIds: ["asset-1"],
    });
    await confirmUploadBatch({
      batchId: batch.batch_id,
      clientIds: ["asset-1"],
    });
    await createImport({
      uploadBatchId: batch.batch_id,
      manifest,
      idempotencyKey: "import-key",
    });
    await confirmImport({
      importId: job.id,
      idempotencyKey: "confirm-key",
    });
    await getImport({ importId: job.id });

    expect(mockedRequest.mock.calls).toEqual([
      [
        "/api/v1/storage/upload-batches",
        {
          method: "POST",
          headers: { "Idempotency-Key": "upload-key" },
          json: {
            supplier_product_id: "16881234",
            items: [
              {
                client_id: "asset-1",
                filename: "asset-1.png",
                content_type: "image/png",
                byte_size: 7,
                sha256: "1".repeat(64),
              },
            ],
          },
          signal: undefined,
        },
      ],
      [
        `/api/v1/storage/upload-batches/${batch.batch_id}/refresh`,
        {
          method: "POST",
          json: { client_ids: ["asset-1"] },
          signal: undefined,
        },
      ],
      [
        `/api/v1/storage/upload-batches/${batch.batch_id}/confirm`,
        {
          method: "POST",
          json: { client_ids: ["asset-1"] },
          signal: undefined,
        },
      ],
      [
        "/api/v1/imports",
        {
          method: "POST",
          headers: { "Idempotency-Key": "import-key" },
          json: {
            upload_batch_id: batch.batch_id,
            manifest,
          },
          signal: undefined,
        },
      ],
      [
        `/api/v1/imports/${job.id}/confirm`,
        {
          method: "POST",
          headers: { "Idempotency-Key": "confirm-key" },
          signal: undefined,
        },
      ],
      [`/api/v1/imports/${job.id}`, { signal: undefined }],
    ]);
    expect(importQueryKeys.detail(job.id)).toEqual([
      "imports",
      "detail",
      job.id,
    ]);
    expect(JSON.stringify(importQueryKeys)).not.toContain("X-Amz");
    expect(JSON.stringify(importQueryKeys)).not.toContain("object_key");
  });

  test("mirrors backend status enums and accepts response_model_exclude_none payloads", () => {
    const batch: UploadBatchResponse = {
      batch_id: "11111111-1111-4111-8111-111111111111",
      snapshot_id: "22222222-2222-4222-8222-222222222222",
      status: "open",
      cleanup_after: "2026-07-27T12:00:00Z",
      items: [
        {
          client_id: "asset-1",
          object_key: "private/asset-1",
          checksum_sha256_base64: "private-checksum",
          status: "pending",
        },
      ],
    };
    const job: ImportJobResponse = {
      id: "33333333-3333-4333-8333-333333333333",
      status: "UPLOADING",
      status_url: "/api/v1/imports/33333333-3333-4333-8333-333333333333",
      retry_count: 0,
      created_at: "2026-07-27T10:00:00Z",
      updated_at: "2026-07-27T10:00:00Z",
    };

    expectTypeOf<UploadBatchStatus>().toEqualTypeOf<
      | "open"
      | "partially_uploaded"
      | "ready_to_confirm"
      | "confirmed"
      | "blocked"
      | "expired"
    >();
    expectTypeOf<UploadBatchItemStatus>().toEqualTypeOf<
      | "pending"
      | "uploaded"
      | "confirmed"
      | "failed_integrity"
      | "expired"
      | "cleanup_pending"
      | "cleaned"
    >();
    expectTypeOf<UploadBatchItemResult>().toEqualTypeOf<
      | "confirmed"
      | "failed_integrity"
      | "object_not_found"
      | "storage_unavailable"
      | "invalid_state"
    >();
    expectTypeOf<ImportJobStatus>().toEqualTypeOf<
      | "UPLOADING"
      | "READY_TO_CONFIRM"
      | "QUEUED"
      | "VALIDATING"
      | "SPLITTING_SKUS"
      | "SUCCEEDED"
      | "FAILED_RETRYABLE"
      | "FAILED_BLOCKED"
    >();
    expectTypeOf(importQueryKeys.list)
      .parameter(0)
      .toEqualTypeOf<ImportJobStatus | null>();
    expect(batch.items[0].result).toBeUndefined();
    expect(job.error).toBeUndefined();
    expect(job.next_retry_at).toBeUndefined();
  });
});

describe("runImportUploadWorkflow", () => {
  test("limits PUT concurrency to three, forwards only browser-safe headers, and preserves orchestration order", async () => {
    const events: string[] = [];
    const pending: Array<() => void> = [];
    let active = 0;
    let peak = 0;
    const workflowServices = services({
      createUploadBatch: vi.fn(async () => {
        events.push("create-upload-batch");
        return uploadBatch(4);
      }),
      confirmUploadBatch: vi.fn(async () => {
        events.push("confirm-upload-batch");
        return confirmedUploadBatch(4);
      }),
      createImport: vi.fn(async () => {
        events.push("create-import");
        return importJob();
      }),
      confirmImport: vi.fn(async () => {
        events.push("confirm-import");
        return importJob("QUEUED");
      }),
    });
    const fetcher = vi.fn(
      async (_input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        events.push("put");
        active += 1;
        peak = Math.max(peak, active);
        await new Promise<void>((resolve) => {
          pending.push(() => {
            active -= 1;
            resolve();
          });
        });
        return new Response(null, { status: 200 });
      },
    );

    const workflow = runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => preflightResult(4),
      services: workflowServices,
      fetcher,
      createIdempotencyKey: vi
        .fn()
        .mockReturnValueOnce("upload-operation")
        .mockReturnValueOnce("import-operation")
        .mockReturnValueOnce("confirm-operation"),
    });

    await vi.waitFor(() => expect(fetcher).toHaveBeenCalledTimes(3));
    expect(peak).toBe(3);
    pending.shift()?.();
    await vi.waitFor(() => expect(fetcher).toHaveBeenCalledTimes(4));
    pending.splice(0).forEach((resolve) => resolve());
    const result = await workflow;

    for (const [, init] of fetcher.mock.calls) {
      const headers = new Headers(init?.headers);
      expect([...headers.keys()].sort()).toEqual([
        "content-type",
        "if-none-match",
        "x-amz-checksum-sha256",
      ]);
      expect(headers.has("Content-Length")).toBe(false);
      expect(init?.method).toBe("PUT");
      expect(init?.body).toBeInstanceOf(File);
    }
    expect(events[0]).toBe("create-upload-batch");
    expect(events.slice(1, 5)).toEqual(["put", "put", "put", "put"]);
    expect(events.slice(5)).toEqual([
      "confirm-upload-batch",
      "create-import",
      "confirm-import",
    ]);
    expect(result).toEqual({
      stage: "COMPLETED",
      importId: "33333333-3333-4333-8333-333333333333",
      importStatus: "QUEUED",
    });
  });

  test("stops before every API and PUT when preflight fails", async () => {
    const workflowServices = services();
    const fetcher = vi.fn();

    const result = await runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => {
        throw new Error("private local path and file details");
      },
      services: workflowServices,
      fetcher,
    });

    expect(result).toEqual({
      stage: "FAILED",
      error: { code: "PREFLIGHT_FAILED", message: "所选清单或素材未通过本地预检查" },
    });
    expect(fetcher).not.toHaveBeenCalled();
    for (const service of Object.values(workflowServices)) {
      expect(service).not.toHaveBeenCalled();
    }
    expect(JSON.stringify(result)).not.toContain("private local path");
  });

  test("refreshes only expired incomplete items and never refreshes completed uploads", async () => {
    const workflowServices = services({
      createUploadBatch: vi.fn(async () => uploadBatch(2)),
      refreshUploadBatch: vi.fn(async () =>
        uploadBatch(1, "refreshed", ["asset-2"]),
      ),
      confirmUploadBatch: vi.fn(async () => confirmedUploadBatch(2)),
    });
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 200 }))
      .mockResolvedValueOnce(new Response(null, { status: 403 }))
      .mockResolvedValueOnce(new Response(null, { status: 200 }));

    const result = await runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => preflightResult(2),
      services: workflowServices,
      fetcher,
    });

    expect(result.stage).toBe("COMPLETED");
    expect(workflowServices.refreshUploadBatch).toHaveBeenCalledWith({
      batchId: "11111111-1111-4111-8111-111111111111",
      clientIds: ["asset-2"],
      signal: expect.any(AbortSignal),
    });
    expect(fetcher.mock.calls.map(([url]) => String(url))).toEqual([
      expect.stringContaining("/asset-1?"),
      expect.stringContaining("/asset-2?"),
      expect.stringContaining("Signature=refreshed"),
    ]);
  });

  test("reuses URL and operation keys for ambiguous retries while a new business operation gets new keys", async () => {
    const keys = [
      "first-upload",
      "first-import",
      "first-confirm",
      "second-upload",
      "second-import",
      "second-confirm",
    ];
    const createIdempotencyKey = vi.fn(() => keys.shift() ?? "unexpected");
    const firstServices = services();
    vi.mocked(firstServices.createUploadBatch)
      .mockRejectedValueOnce(new TypeError("private network diagnostics"))
      .mockResolvedValueOnce(uploadBatch());
    vi.mocked(firstServices.createImport)
      .mockRejectedValueOnce(new TypeError("private network diagnostics"))
      .mockResolvedValueOnce(importJob());
    vi.mocked(firstServices.confirmImport)
      .mockRejectedValueOnce(new TypeError("private network diagnostics"))
      .mockResolvedValueOnce(importJob("QUEUED"));
    const firstFetcher = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("ambiguous browser PUT"))
      .mockRejectedValueOnce(new TypeError("ambiguous browser PUT"));

    const firstResult = await runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => preflightResult(),
      services: firstServices,
      fetcher: firstFetcher,
      createIdempotencyKey,
    });

    expect(firstResult.stage).toBe("COMPLETED");
    expect(firstFetcher.mock.calls.map(([url]) => url)).toHaveLength(2);
    expect(firstFetcher.mock.calls[0][0]).toBe(firstFetcher.mock.calls[1][0]);
    expect(
      vi.mocked(firstServices.createUploadBatch).mock.calls.map(
        ([input]) => input.idempotencyKey,
      ),
    ).toEqual(["first-upload", "first-upload"]);
    expect(
      vi.mocked(firstServices.createImport).mock.calls.map(
        ([input]) => input.idempotencyKey,
      ),
    ).toEqual(["first-import", "first-import"]);
    expect(
      vi.mocked(firstServices.confirmImport).mock.calls.map(
        ([input]) => input.idempotencyKey,
      ),
    ).toEqual(["first-confirm", "first-confirm"]);
    expect(firstServices.confirmUploadBatch).toHaveBeenCalledTimes(1);

    const secondServices = services();
    await runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => preflightResult(),
      services: secondServices,
      fetcher: vi.fn(async () => new Response(null, { status: 200 })),
      createIdempotencyKey,
    });

    expect(
      vi.mocked(secondServices.createUploadBatch).mock.calls[0][0]
        .idempotencyKey,
    ).toBe("second-upload");
    expect(
      vi.mocked(secondServices.createImport).mock.calls[0][0].idempotencyKey,
    ).toBe("second-import");
    expect(
      vi.mocked(secondServices.confirmImport).mock.calls[0][0]
        .idempotencyKey,
    ).toBe("second-confirm");
    expect(createIdempotencyKey).toHaveBeenCalledTimes(6);
  });

  test.each([409, 412])(
    "lets confirm adjudicate a lost successful PUT when same-URL retry returns %s",
    async (retryStatus) => {
      const workflowServices = services();
      const firstError = new TypeError("response lost after object write");
      const fetcher = vi
        .fn()
        .mockRejectedValueOnce(firstError)
        .mockResolvedValueOnce(new Response(null, { status: retryStatus }));

      const result = await runImportUploadWorkflow({
        supplierProductId: "16881234",
        manifest,
        preflight: async () => preflightResult(),
        services: workflowServices,
        fetcher,
      });

      expect(result.stage).toBe("COMPLETED");
      expect(fetcher).toHaveBeenCalledTimes(2);
      expect(fetcher.mock.calls[1][0]).toBe(fetcher.mock.calls[0][0]);
      expect(fetcher.mock.calls[1][1]?.headers).toBe(
        fetcher.mock.calls[0][1]?.headers,
      );
      expect(workflowServices.confirmUploadBatch).toHaveBeenCalledTimes(1);
      expect(workflowServices.createImport).toHaveBeenCalledTimes(1);
    },
  );

  test("retries 5xx with the same URL and lets confirm adjudicate after the finite retry is exhausted", async () => {
    const workflowServices = services();
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(new Response(null, { status: 502 }));

    const result = await runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => preflightResult(),
      services: workflowServices,
      fetcher,
    });

    expect(result.stage).toBe("COMPLETED");
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(fetcher.mock.calls[1][0]).toBe(fetcher.mock.calls[0][0]);
    expect(fetcher.mock.calls[1][1]?.headers).toBe(
      fetcher.mock.calls[0][1]?.headers,
    );
    expect(workflowServices.confirmUploadBatch).toHaveBeenCalledTimes(1);
  });

  test("fails a deterministic non-expiry 4xx without confirm or delete", async () => {
    const workflowServices = services();

    const result = await runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => preflightResult(),
      services: workflowServices,
      fetcher: vi.fn(async () => new Response(null, { status: 400 })),
    });

    expect(result).toEqual({
      stage: "FAILED",
      error: {
        code: "UPLOAD_FAILED",
        message: "素材上传失败，请检查网络后重试",
      },
    });
    expect(workflowServices.confirmUploadBatch).not.toHaveBeenCalled();
    expect(workflowServices.createImport).not.toHaveBeenCalled();
    expect(Object.keys(workflowServices)).not.toContain("deleteUploadBatch");
  });

  test("lets upload confirmation reject ambiguous PUTs before any import write", async () => {
    const workflowServices = services({
      confirmUploadBatch: vi.fn(
        async (): Promise<UploadBatchResponse> => ({
          ...uploadBatch(),
          status: "open",
          items: uploadBatch().items.map(
            ({ upload_url, required_headers, ...item }) => ({
              ...item,
              result: "object_not_found",
            }),
          ),
        }),
      ),
    });
    const fetcher = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("ambiguous browser PUT"))
      .mockRejectedValueOnce(new TypeError("ambiguous browser PUT"));

    const result = await runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => preflightResult(),
      services: workflowServices,
      fetcher,
    });

    expect(result).toEqual({
      stage: "FAILED",
      error: {
        code: "UPLOAD_CONFIRMATION_INCOMPLETE",
        message: "上传批次未完整确认，请重新检查素材后创建新导入",
      },
    });
    expect(workflowServices.createImport).not.toHaveBeenCalled();
    expect(workflowServices.confirmImport).not.toHaveBeenCalled();
  });

  test("aborts unfinished PUTs, skips deletion and downstream writes, and exposes only sanitized closed state", async () => {
    const controller = new AbortController();
    const workflowServices = services({
      createUploadBatch: vi.fn(async () => uploadBatch(3)),
    });
    const transitions: ImportUploadWorkflowSnapshot[] = [];
    const fetcher = vi.fn(
      async (_input: RequestInfo | URL, init?: RequestInit): Promise<Response> =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener(
            "abort",
            () => reject(new DOMException("private URL aborted", "AbortError")),
            { once: true },
          );
        }),
    );
    const historyPush = vi.spyOn(history, "pushState");
    const historyReplace = vi.spyOn(history, "replaceState");
    const storageWrite = vi.spyOn(Storage.prototype, "setItem");
    const consoleLog = vi.spyOn(console, "log").mockImplementation(() => undefined);
    const consoleWarn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const consoleError = vi
      .spyOn(console, "error")
      .mockImplementation(() => undefined);
    const queryClient = new QueryClient();
    const queryWrite = vi.spyOn(queryClient, "setQueryData");

    const workflow = runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => preflightResult(3),
      services: workflowServices,
      fetcher,
      signal: controller.signal,
      onTransition: (snapshot) => transitions.push(snapshot),
    });
    await vi.waitFor(() => expect(fetcher).toHaveBeenCalledTimes(3));
    controller.abort();
    const result = await workflow;

    expect(fetcher.mock.calls.every(([, init]) => init?.signal?.aborted)).toBe(true);
    expect(result).toEqual({ stage: "CANCELLED" });
    expect(transitions.at(-1)).toEqual({ stage: "CANCELLED" });
    expect(workflowServices.confirmUploadBatch).not.toHaveBeenCalled();
    expect(workflowServices.createImport).not.toHaveBeenCalled();
    expect(workflowServices.confirmImport).not.toHaveBeenCalled();
    expect(Object.keys(workflowServices)).not.toContain("deleteUploadBatch");
    expect(historyPush).not.toHaveBeenCalled();
    expect(historyReplace).not.toHaveBeenCalled();
    expect(storageWrite).not.toHaveBeenCalled();
    expect(queryWrite).not.toHaveBeenCalled();
    expect(consoleLog).not.toHaveBeenCalled();
    expect(consoleWarn).not.toHaveBeenCalled();
    expect(consoleError).not.toHaveBeenCalled();
    const exposed = JSON.stringify({ result, transitions });
    expect(exposed).not.toContain("X-Amz");
    expect(exposed).not.toContain("private/");
    expect(exposed).not.toContain("File");
    expect(exposed).not.toContain("first-upload");
  });

  test("checks cancellation again before every downstream write even when an adapter ignores AbortSignal", async () => {
    const controller = new AbortController();
    let finishUploadConfirmation: (() => void) | undefined;
    const workflowServices = services({
      confirmUploadBatch: vi.fn(
        async () =>
          new Promise<UploadBatchResponse>((resolve) => {
            finishUploadConfirmation = () =>
              resolve({ ...uploadBatch(), status: "confirmed" });
          }),
      ),
    });

    const workflow = runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => preflightResult(),
      services: workflowServices,
      fetcher: vi.fn(async () => new Response(null, { status: 200 })),
      signal: controller.signal,
    });
    await vi.waitFor(() =>
      expect(workflowServices.confirmUploadBatch).toHaveBeenCalledTimes(1),
    );
    controller.abort();
    finishUploadConfirmation?.();
    const result = await workflow;

    expect(result).toEqual({ stage: "CANCELLED" });
    expect(workflowServices.createImport).not.toHaveBeenCalled();
    expect(workflowServices.confirmImport).not.toHaveBeenCalled();
  });

  test.each([
    {
      stage: "CREATING_BATCH",
      expected: [0, 0, 0, 0, 0],
    },
    {
      stage: "UPLOADING",
      expected: [1, 0, 0, 0, 0],
    },
    {
      stage: "CONFIRMING_UPLOAD",
      expected: [1, 1, 0, 0, 0],
    },
    {
      stage: "CREATING_IMPORT",
      expected: [1, 1, 1, 0, 0],
    },
    {
      stage: "CONFIRMING_IMPORT",
      expected: [1, 1, 1, 1, 0],
    },
  ] as const)(
    "fails closed when onTransition aborts synchronously at $stage",
    async ({ stage, expected }) => {
      const controller = new AbortController();
      const workflowServices = services();
      const fetcher = vi.fn(async () => new Response(null, { status: 200 }));

      const result = await runImportUploadWorkflow({
        supplierProductId: "16881234",
        manifest,
        preflight: async () => preflightResult(),
        services: workflowServices,
        fetcher,
        signal: controller.signal,
        onTransition: (snapshot) => {
          if (snapshot.stage === stage) {
            controller.abort();
          }
        },
      });

      expect(result).toEqual({ stage: "CANCELLED" });
      expect([
        vi.mocked(workflowServices.createUploadBatch).mock.calls.length,
        fetcher.mock.calls.length,
        vi.mocked(workflowServices.confirmUploadBatch).mock.calls.length,
        vi.mocked(workflowServices.createImport).mock.calls.length,
        vi.mocked(workflowServices.confirmImport).mock.calls.length,
      ]).toEqual(expected);
    },
  );

  test("does not start a second PUT after the first 5xx synchronously cancels", async () => {
    const controller = new AbortController();
    const workflowServices = services();
    const fetcher = vi.fn(async () => {
      controller.abort();
      return new Response(null, { status: 503 });
    });

    const result = await runImportUploadWorkflow({
      supplierProductId: "16881234",
      manifest,
      preflight: async () => preflightResult(),
      services: workflowServices,
      fetcher,
      signal: controller.signal,
    });

    expect(result).toEqual({ stage: "CANCELLED" });
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(workflowServices.confirmUploadBatch).not.toHaveBeenCalled();
  });
});
