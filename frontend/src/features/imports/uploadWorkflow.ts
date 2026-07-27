import { ApiError } from "@/shared/api/errors";
import { createOperationIdempotencyKey } from "@/shared/lib/idempotency";
import {
  confirmImport,
  confirmUploadBatch,
  createImport,
  createUploadBatch,
  getImport,
  refreshUploadBatch,
  type ConfirmImportInput,
  type CreateImportInput,
  type CreateUploadBatchInput,
  type GetImportInput,
  type ImportJobStatus,
  type ImportJobResponse,
  type UploadBatchActionInput,
  type UploadBatchItemResponse,
  type UploadBatchResponse,
} from "./api";
import type {
  ImportFilesPreflightResult,
  ImportManifestCandidate,
  PreflightImportFile,
} from "./types";

export type ImportUploadWorkflowStage =
  | "PREFLIGHT"
  | "CREATING_BATCH"
  | "UPLOADING"
  | "CONFIRMING_UPLOAD"
  | "CREATING_IMPORT"
  | "CONFIRMING_IMPORT"
  | "COMPLETED"
  | "FAILED"
  | "CANCELLED";

export interface SanitizedWorkflowError {
  code: string;
  message: string;
  requestId?: string;
}

export type ImportUploadWorkflowSnapshot =
  | { stage: Exclude<ImportUploadWorkflowStage, "FAILED"> }
  | { stage: "FAILED"; error: SanitizedWorkflowError };

export type ImportUploadWorkflowResult =
  | {
      stage: "COMPLETED";
      importId: string;
      importStatus: ImportJobStatus;
    }
  | { stage: "FAILED"; error: SanitizedWorkflowError }
  | { stage: "CANCELLED" };

export interface ImportUploadWorkflowServices {
  createUploadBatch(input: CreateUploadBatchInput): Promise<UploadBatchResponse>;
  refreshUploadBatch(input: UploadBatchActionInput): Promise<UploadBatchResponse>;
  confirmUploadBatch(input: UploadBatchActionInput): Promise<UploadBatchResponse>;
  createImport(input: CreateImportInput): Promise<ImportJobResponse>;
  confirmImport(input: ConfirmImportInput): Promise<ImportJobResponse>;
  getImport(input: GetImportInput): Promise<ImportJobResponse>;
}

type UploadFetcher = (
  input: RequestInfo | URL,
  init?: RequestInit,
) => Promise<Response>;

export interface RunImportUploadWorkflowInput {
  supplierProductId: string;
  manifest: ImportManifestCandidate;
  preflight(signal: AbortSignal): Promise<ImportFilesPreflightResult>;
  services?: ImportUploadWorkflowServices;
  fetcher?: UploadFetcher;
  createIdempotencyKey?: () => string;
  signal?: AbortSignal;
  onTransition?: (snapshot: ImportUploadWorkflowSnapshot) => void;
}

interface PrivateUploadItem {
  readonly clientId: string;
  file: File | null;
  uploadUrl: string | null;
  requiredHeaders: Readonly<Record<string, string>> | null;
}

type UploadOutcome = "COMPLETED" | "EXPIRED" | "AMBIGUOUS";

class WorkflowFailure extends Error {
  constructor(
    readonly code: string,
    readonly safeMessage: string,
  ) {
    super(code);
    this.name = "WorkflowFailure";
  }
}

const defaultServices: ImportUploadWorkflowServices = {
  createUploadBatch,
  refreshUploadBatch,
  confirmUploadBatch,
  createImport,
  confirmImport,
  getImport,
};

const BROWSER_HEADER_NAMES = new Map<string, string>([
  ["content-type", "Content-Type"],
  ["x-amz-checksum-sha256", "x-amz-checksum-sha256"],
  ["if-none-match", "If-None-Match"],
]);

function standardAbortError(): DOMException {
  return new DOMException("The operation was aborted.", "AbortError");
}

function throwIfAborted(signal: AbortSignal): void {
  if (signal.aborted) {
    throw standardAbortError();
  }
}

function isAbort(error: unknown, signal: AbortSignal): boolean {
  return (
    signal.aborted ||
    (error instanceof DOMException && error.name === "AbortError") ||
    (error instanceof Error && error.name === "AbortError")
  );
}

function toSafeError(error: unknown): SanitizedWorkflowError {
  if (error instanceof WorkflowFailure) {
    return { code: error.code, message: error.safeMessage };
  }
  if (error instanceof ApiError) {
    return {
      code: error.code,
      message: "服务器未能完成当前操作，请按页面提示重试",
      ...(error.requestId ? { requestId: error.requestId } : {}),
    };
  }
  return {
    code: "NETWORK_UNAVAILABLE",
    message: "网络请求结果不明确，请检查连接后重试",
  };
}

async function retryAmbiguous<T>(
  operation: () => Promise<T>,
  signal: AbortSignal,
): Promise<T> {
  throwIfAborted(signal);
  try {
    const result = await operation();
    throwIfAborted(signal);
    return result;
  } catch (error) {
    if (isAbort(error, signal) || error instanceof ApiError) {
      throw error;
    }
    throwIfAborted(signal);
    const result = await operation();
    throwIfAborted(signal);
    return result;
  }
}

function browserHeaders(
  providedHeaders: Readonly<Record<string, string>> | null,
): Headers {
  const result = new Headers();
  for (const [name, value] of Object.entries(providedHeaders ?? {})) {
    const allowedName = BROWSER_HEADER_NAMES.get(name.toLowerCase());
    if (allowedName) {
      result.set(allowedName, value);
    }
  }
  return result;
}

function clearPrivateItem(item: PrivateUploadItem): void {
  item.file = null;
  item.uploadUrl = null;
  item.requiredHeaders = null;
}

function privateUploadItem(
  local: PreflightImportFile,
  remote: UploadBatchItemResponse,
): PrivateUploadItem {
  if (!remote.upload_url || !remote.required_headers) {
    throw new WorkflowFailure(
      "UPLOAD_RESPONSE_INVALID",
      "上传服务返回的数据不完整，请重新创建导入",
    );
  }
  return {
    clientId: local.clientId,
    file: local.file,
    uploadUrl: remote.upload_url,
    requiredHeaders: remote.required_headers,
  };
}

function pairUploadItems(
  preflight: ImportFilesPreflightResult,
  batch: UploadBatchResponse,
): PrivateUploadItem[] {
  const responseByClientId = new Map(
    batch.items.map((item) => [item.client_id, item]),
  );
  return preflight.items.map((item) => {
    const responseItem = responseByClientId.get(item.clientId);
    if (!responseItem) {
      throw new WorkflowFailure(
        "UPLOAD_RESPONSE_INVALID",
        "上传服务返回的数据不完整，请重新创建导入",
      );
    }
    return privateUploadItem(item, responseItem);
  });
}

async function uploadOne(
  item: PrivateUploadItem,
  fetcher: UploadFetcher,
  signal: AbortSignal,
): Promise<UploadOutcome> {
  if (!item.file || !item.uploadUrl) {
    throw new WorkflowFailure(
      "UPLOAD_RESPONSE_INVALID",
      "上传服务返回的数据不完整，请重新创建导入",
    );
  }
  const uploadUrl = item.uploadUrl;
  const request: RequestInit = {
    method: "PUT",
    body: item.file,
    headers: browserHeaders(item.requiredHeaders),
    signal,
  };
  for (let attempt = 0; attempt < 2; attempt += 1) {
    throwIfAborted(signal);
    try {
      const response = await fetcher(uploadUrl, request);
      throwIfAborted(signal);
      if (response.ok) {
        return "COMPLETED";
      }
      if (response.status === 401 || response.status === 403) {
        return "EXPIRED";
      }
      if (response.status === 409 || response.status === 412) {
        return "AMBIGUOUS";
      }
      if (response.status >= 500) {
        if (attempt === 1) {
          return "AMBIGUOUS";
        }
        continue;
      }
      throw new WorkflowFailure(
        "UPLOAD_FAILED",
        "素材上传失败，请检查网络后重试",
      );
    } catch (error) {
      if (isAbort(error, signal) || error instanceof WorkflowFailure) {
        throw error;
      }
      if (attempt === 1) {
        return "AMBIGUOUS";
      }
    }
  }
  return "AMBIGUOUS";
}

async function uploadWithLimit(
  items: readonly PrivateUploadItem[],
  fetcher: UploadFetcher,
  signal: AbortSignal,
): Promise<PrivateUploadItem[]> {
  let nextIndex = 0;
  const expired: PrivateUploadItem[] = [];
  const failures: unknown[] = [];
  const worker = async () => {
    while (nextIndex < items.length && !signal.aborted) {
      const item = items[nextIndex];
      nextIndex += 1;
      try {
        const outcome = await uploadOne(item, fetcher, signal);
        if (outcome === "EXPIRED") {
          item.uploadUrl = null;
          item.requiredHeaders = null;
          expired.push(item);
        } else {
          clearPrivateItem(item);
        }
      } catch (error) {
        failures.push(error);
        clearPrivateItem(item);
      }
    }
  };
  await Promise.all(
    Array.from({ length: Math.min(3, items.length) }, () => worker()),
  );
  if (signal.aborted) {
    throw standardAbortError();
  }
  if (failures.length > 0) {
    throw failures[0];
  }
  return expired;
}

function applyRefreshedItems(
  expired: readonly PrivateUploadItem[],
  refreshed: UploadBatchResponse,
): void {
  const refreshedByClientId = new Map(
    refreshed.items.map((item) => [item.client_id, item]),
  );
  for (const item of expired) {
    const responseItem = refreshedByClientId.get(item.clientId);
    if (
      !item.file ||
      !responseItem?.upload_url ||
      !responseItem.required_headers
    ) {
      throw new WorkflowFailure(
        "UPLOAD_RESPONSE_INVALID",
        "上传地址刷新失败，请重新创建导入",
      );
    }
    item.uploadUrl = responseItem.upload_url;
    item.requiredHeaders = responseItem.required_headers;
  }
}

function requireConfirmedUploadBatch(
  confirmation: UploadBatchResponse,
  clientIds: readonly string[],
): void {
  const confirmedByClientId = new Map(
    confirmation.items.map((item) => [item.client_id, item]),
  );
  const everyRequestedItemConfirmed = clientIds.every((clientId) => {
    const item = confirmedByClientId.get(clientId);
    return item?.status === "confirmed" && item.result === "confirmed";
  });
  if (
    confirmation.status !== "confirmed" ||
    !everyRequestedItemConfirmed
  ) {
    throw new WorkflowFailure(
      "UPLOAD_CONFIRMATION_INCOMPLETE",
      "上传批次未完整确认，请重新检查素材后创建新导入",
    );
  }
}

export async function runImportUploadWorkflow({
  supplierProductId,
  manifest,
  preflight,
  services = defaultServices,
  fetcher = (input, init) => globalThis.fetch(input, init),
  createIdempotencyKey = createOperationIdempotencyKey,
  signal,
  onTransition,
}: RunImportUploadWorkflowInput): Promise<ImportUploadWorkflowResult> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  signal?.addEventListener("abort", abort, { once: true });
  if (signal?.aborted) {
    controller.abort();
  }
  const emit = (snapshot: ImportUploadWorkflowSnapshot) => {
    try {
      onTransition?.(snapshot);
    } catch {
      // Observers cannot alter workflow integrity or receive private state.
    }
  };
  let preparedItems: PrivateUploadItem[] = [];
  let preflightData: ImportFilesPreflightResult | null = null;
  let preflightCompleted = false;
  let batchResponse: UploadBatchResponse | null = null;
  let batchId: string | null = null;
  let clientIds: string[] = [];
  let uploadIdempotencyKey: string | null = null;
  let importIdempotencyKey: string | null = null;
  let confirmIdempotencyKey: string | null = null;

  try {
    emit({ stage: "PREFLIGHT" });
    preflightData = await preflight(controller.signal);
    preflightCompleted = true;
    if (controller.signal.aborted) {
      throw standardAbortError();
    }

    emit({ stage: "CREATING_BATCH" });
    uploadIdempotencyKey = createIdempotencyKey();
    batchResponse = await retryAmbiguous(
      () =>
        services.createUploadBatch({
          supplierProductId,
          items: preflightData!.items.map((item) => ({
            clientId: item.clientId,
            filename: item.file.name,
            contentType: item.file.type,
            byteSize: item.file.size,
            sha256: item.sha256,
          })),
          idempotencyKey: uploadIdempotencyKey!,
          signal: controller.signal,
        }),
      controller.signal,
    );
    batchId = batchResponse.batch_id;
    clientIds = preflightData.items.map((item) => item.clientId);
    preparedItems = pairUploadItems(preflightData, batchResponse);
    batchResponse = null;
    preflightData = null;

    emit({ stage: "UPLOADING" });
    const expiredItems = await uploadWithLimit(
      preparedItems,
      fetcher,
      controller.signal,
    );
    if (expiredItems.length > 0) {
      const refreshed = await retryAmbiguous(
        () =>
          services.refreshUploadBatch({
            batchId: batchId!,
            clientIds: expiredItems.map((item) => item.clientId),
            signal: controller.signal,
          }),
        controller.signal,
      );
      applyRefreshedItems(expiredItems, refreshed);
      const stillExpired = await uploadWithLimit(
        expiredItems,
        fetcher,
        controller.signal,
      );
      if (stillExpired.length > 0) {
        throw new WorkflowFailure(
          "UPLOAD_URL_EXPIRED",
          "上传地址已过期，请重新创建导入",
        );
      }
    }

    emit({ stage: "CONFIRMING_UPLOAD" });
    const uploadConfirmation = await retryAmbiguous(
      () =>
        services.confirmUploadBatch({
          batchId: batchId!,
          clientIds,
          signal: controller.signal,
      }),
      controller.signal,
    );
    requireConfirmedUploadBatch(uploadConfirmation, clientIds);

    emit({ stage: "CREATING_IMPORT" });
    importIdempotencyKey = createIdempotencyKey();
    const createdImport = await retryAmbiguous(
      () =>
        services.createImport({
          uploadBatchId: batchId!,
          manifest,
          idempotencyKey: importIdempotencyKey!,
          signal: controller.signal,
        }),
      controller.signal,
    );

    emit({ stage: "CONFIRMING_IMPORT" });
    confirmIdempotencyKey = createIdempotencyKey();
    const confirmedImport = await retryAmbiguous(
      () =>
        services.confirmImport({
          importId: createdImport.id,
          idempotencyKey: confirmIdempotencyKey!,
          signal: controller.signal,
        }),
      controller.signal,
    );
    const result: ImportUploadWorkflowResult = {
      stage: "COMPLETED",
      importId: confirmedImport.id,
      importStatus: confirmedImport.status,
    };
    emit({ stage: "COMPLETED" });
    return result;
  } catch (error) {
    if (isAbort(error, controller.signal)) {
      const result = { stage: "CANCELLED" } as const;
      emit(result);
      return result;
    }
    const safeError =
      !preflightCompleted
        ? {
            code: "PREFLIGHT_FAILED",
            message: "所选清单或素材未通过本地预检查",
          }
        : toSafeError(error);
    const result = { stage: "FAILED", error: safeError } as const;
    emit(result);
    return result;
  } finally {
    signal?.removeEventListener("abort", abort);
    for (const item of preparedItems) {
      clearPrivateItem(item);
    }
    preparedItems.length = 0;
    preflightData = null;
    batchResponse = null;
    batchId = null;
    clientIds.length = 0;
    uploadIdempotencyKey = null;
    importIdempotencyKey = null;
    confirmIdempotencyKey = null;
  }
}
