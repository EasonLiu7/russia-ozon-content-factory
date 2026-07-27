export function createOperationIdempotencyKey(): string {
  return globalThis.crypto.randomUUID();
}
