export class ApiError extends Error {
  readonly code: string;
  readonly requestId: string | null;
  readonly status: number;

  constructor({
    code,
    message,
    requestId,
    status,
  }: {
    code: string;
    message: string;
    requestId: string | null;
    status: number;
  }) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.requestId = requestId;
    this.status = status;
  }
}
