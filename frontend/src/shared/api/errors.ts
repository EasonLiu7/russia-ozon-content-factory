export class ApiError extends Error {
  readonly code: string;
  readonly currentVersion: number | null;
  readonly requestId: string | null;
  readonly status: number;

  constructor({
    code,
    currentVersion = null,
    message,
    requestId,
    status,
  }: {
    code: string;
    currentVersion?: number | null;
    message: string;
    requestId: string | null;
    status: number;
  }) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.currentVersion = currentVersion;
    this.requestId = requestId;
    this.status = status;
  }
}
