const MAX_HASH_CONCURRENCY = 4;

function abortError(): DOMException {
  return new DOMException("摘要计算已取消", "AbortError");
}

function throwIfAborted(signal?: AbortSignal): void {
  if (signal?.aborted) {
    throw abortError();
  }
}

async function withAbort<T>(
  operation: Promise<T>,
  signal?: AbortSignal,
): Promise<T> {
  if (!signal) {
    return operation;
  }
  throwIfAborted(signal);

  return await new Promise<T>((resolve, reject) => {
    const onAbort = () => reject(abortError());
    signal.addEventListener("abort", onAbort, { once: true });
    operation.then(resolve, reject).finally(() => {
      signal.removeEventListener("abort", onAbort);
    });
  });
}

function readWithFileReader(
  file: Blob,
  signal?: AbortSignal,
): Promise<ArrayBuffer> {
  throwIfAborted(signal);
  return new Promise<ArrayBuffer>((resolve, reject) => {
    const reader = new FileReader();
    let settled = false;
    const cleanup = () => {
      signal?.removeEventListener("abort", onSignalAbort);
      reader.onload = null;
      reader.onerror = null;
      reader.onabort = null;
    };
    const resolveOnce = (value: ArrayBuffer) => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      resolve(value);
    };
    const rejectOnce = (error: Error) => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      reject(error);
    };
    const onSignalAbort = () => {
      if (settled) {
        return;
      }
      reader.abort();
      rejectOnce(abortError());
    };
    reader.onload = () => {
      if (reader.result instanceof ArrayBuffer) {
        resolveOnce(reader.result);
      } else {
        rejectOnce(new Error("素材读取失败"));
      }
    };
    reader.onerror = () => {
      rejectOnce(new Error("素材读取失败"));
    };
    reader.onabort = () => {
      rejectOnce(abortError());
    };
    signal?.addEventListener("abort", onSignalAbort, { once: true });
    if (signal?.aborted) {
      onSignalAbort();
      return;
    }
    try {
      reader.readAsArrayBuffer(file);
    } catch {
      rejectOnce(new Error("素材读取失败"));
    }
  });
}

function readBlobBytes(
  file: Blob,
  signal?: AbortSignal,
): Promise<ArrayBuffer> {
  if (signal) {
    return readWithFileReader(file, signal);
  }
  if (typeof file.arrayBuffer === "function") {
    return file.arrayBuffer();
  }
  return readWithFileReader(file);
}

function toHex(bytes: ArrayBuffer): string {
  return Array.from(new Uint8Array(bytes), (value) =>
    value.toString(16).padStart(2, "0"),
  ).join("");
}

export async function sha256File(
  file: Blob,
  signal?: AbortSignal,
): Promise<string> {
  throwIfAborted(signal);
  const bytes = await readBlobBytes(file, signal);
  throwIfAborted(signal);
  const digest = await withAbort(
    globalThis.crypto.subtle.digest("SHA-256", bytes),
    signal,
  );
  throwIfAborted(signal);
  return toHex(digest);
}

export async function hashFilesWithLimit(
  files: readonly Blob[],
  concurrency: number,
  signal?: AbortSignal,
): Promise<string[]> {
  if (
    !Number.isInteger(concurrency) ||
    concurrency < 1 ||
    concurrency > MAX_HASH_CONCURRENCY
  ) {
    throw new RangeError("摘要并发数必须是 1 到 4 的整数");
  }
  throwIfAborted(signal);

  const hashes = new Array<string>(files.length);
  let nextIndex = 0;

  async function worker(): Promise<void> {
    while (true) {
      throwIfAborted(signal);
      const index = nextIndex;
      if (index >= files.length) {
        return;
      }
      nextIndex += 1;
      hashes[index] = await sha256File(files[index], signal);
    }
  }

  const workerCount = Math.min(concurrency, files.length);
  await Promise.all(Array.from({ length: workerCount }, () => worker()));
  return hashes;
}
