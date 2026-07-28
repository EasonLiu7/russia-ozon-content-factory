import { ApiError } from "./errors";

type Fetcher = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;
type SessionInvalidHandler = (error: ApiError) => Promise<void> | void;
const URL_CONTROL_CHARACTERS = /[\u0000-\u001f\u007f]/u;

export type ApiRequestOptions = Omit<RequestInit, "body"> & {
  json?: unknown;
};

type StructuredError = {
  code: string;
  message: string;
  current_version?: unknown;
};

export type TenantRequestContext = {
  organizationId: string;
  businessSpaceId: string;
};

function isStructuredError(value: unknown): value is StructuredError {
  if (typeof value !== "object" || value === null) {
    return false;
  }

  const candidate = value as Record<string, unknown>;
  return typeof candidate.code === "string" && typeof candidate.message === "string";
}

function ensureRelativePath(path: string) {
  if (
    !path.startsWith("/") ||
    path.startsWith("//") ||
    path.includes("\\") ||
    URL_CONTROL_CHARACTERS.test(path)
  ) {
    throw new Error("API 路径必须是站内绝对路径");
  }
}

async function readJson(response: Response): Promise<unknown> {
  const contentType = response.headers.get("Content-Type") ?? "";
  if (!contentType.toLowerCase().includes("application/json")) {
    return undefined;
  }

  return response.json();
}

export class ApiClient {
  private sessionInvalidHandler: SessionInvalidHandler | undefined;
  private tenantContext: TenantRequestContext | undefined;

  constructor(
    private readonly fetcher: Fetcher = (input, init) => globalThis.fetch(input, init),
  ) {}

  registerSessionInvalidHandler(handler: SessionInvalidHandler): () => void {
    this.sessionInvalidHandler = handler;

    return () => {
      if (this.sessionInvalidHandler === handler) {
        this.sessionInvalidHandler = undefined;
      }
    };
  }

  setTenantContext(context: TenantRequestContext | undefined): void {
    this.tenantContext = context;
  }

  async request<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
    ensureRelativePath(path);

    const { headers: providedHeaders, json, ...requestOptions } = options;
    const headers = new Headers(providedHeaders);
    if (this.tenantContext && !path.startsWith("/api/v1/auth/")) {
      headers.set("X-Organization-ID", this.tenantContext.organizationId);
      headers.set("X-Business-Space-ID", this.tenantContext.businessSpaceId);
    }
    let body: BodyInit | undefined;
    if (json !== undefined) {
      headers.set("Content-Type", "application/json");
      body = JSON.stringify(json);
    }

    const response = await this.fetcher(path, {
      ...requestOptions,
      body,
      credentials: "include",
      headers,
    });

    if (!response.ok) {
      const payload = await readJson(response);
      const error = isStructuredError(payload)
        ? payload
        : { code: "REQUEST_FAILED", message: "请求失败，请稍后重试" };
      const apiError = new ApiError({
        code: error.code,
        currentVersion:
          response.status === 409 &&
          error.code === "SKU_CONFIG_VERSION_CONFLICT" &&
          Number.isInteger(error.current_version) &&
          (error.current_version as number) >= 0
            ? (error.current_version as number)
            : null,
        message: error.message,
        requestId: response.headers.get("X-Request-ID"),
        status: response.status,
      });

      if (apiError.status === 401 && apiError.code === "SESSION_INVALID") {
        try {
          await this.sessionInvalidHandler?.(apiError);
        } catch {
          // The request contract must preserve the original structured API error.
        }
      }

      throw apiError;
    }

    if (response.status === 204) {
      return undefined as T;
    }

    return (await readJson(response)) as T;
  }
}

export const apiClient = new ApiClient();
