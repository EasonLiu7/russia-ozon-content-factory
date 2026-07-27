import { expect, type Page, type TestInfo } from "@playwright/test";

export type UploadHandle = {
  batchId: string;
  clientId: string;
  objectKey: string;
  uploadUrl: string;
  requiredHeaders: Record<string, string>;
  expiresAt: string;
  bytes: number[];
};

type BrowserResult = {
  ok: boolean;
  status: number | null;
  body?: Record<string, unknown>;
};

type StorageE2EWindow = typeof window & {
  __storageE2eConsole?: string[];
  __storageE2eSerializeConsoleValue?: (value: unknown) => string;
};

export function installConsoleSerializerInBrowser(): void {
  const safeString = (value: unknown): string => {
    try {
      return String(value);
    } catch {
      return "[unserializable]";
    }
  };
  const serialize = (
    value: unknown,
    ancestors: Set<object> = new Set<object>(),
  ): string => {
    if (
      value === null
      || typeof value === "string"
      || typeof value === "number"
      || typeof value === "boolean"
      || typeof value === "bigint"
      || typeof value === "undefined"
      || typeof value === "symbol"
      || typeof value === "function"
    ) {
      return safeString(value);
    }
    if (ancestors.has(value)) {
      return `[Circular:${safeString(value)}]`;
    }
    const nextAncestors = new Set(ancestors);
    nextAncestors.add(value);
    let keys: string[];
    try {
      keys = Object.getOwnPropertyNames(value).sort();
    } catch {
      return safeString(value);
    }
    const entries = keys.map((key) => {
      try {
        return `${key}:${serialize((value as Record<string, unknown>)[key], nextAncestors)}`;
      } catch (error) {
        return `${key}:[Thrown:${safeString(error)}]`;
      }
    });
    return `{${entries.join(",")}}`;
  };
  (window as StorageE2EWindow).__storageE2eSerializeConsoleValue = serialize;
}

export async function installApplicationConsoleCapture(page: Page): Promise<void> {
  await page.addInitScript(installConsoleSerializerInBrowser);
  await page.addInitScript(() => {
    const state = window as StorageE2EWindow;
    state.__storageE2eConsole = [];
    for (const method of ["debug", "error", "info", "log", "warn"] as const) {
      const original = console[method].bind(console);
      console[method] = (...values: unknown[]) => {
        state.__storageE2eConsole?.push(
          values
            .map((value) => state.__storageE2eSerializeConsoleValue?.(value) ?? String(value))
            .join(" "),
        );
        original(...values);
      };
    }
  });
}

export async function openStorageApp(
  page: Page,
  origin = "http://127.0.0.1:18080",
): Promise<void> {
  await page.goto(`${origin}/login`);
  await expect(page.locator("body")).toBeVisible();
}

export async function createUpload(
  page: Page,
  suffix: string,
  bytes = [137, 80, 78, 71, 13, 10, 26, 10],
): Promise<UploadHandle> {
  return page.evaluate(
    async ({ suffix: browserSuffix, content }) => {
      const data = new Uint8Array(content);
      const digest = await crypto.subtle.digest("SHA-256", data);
      const sha256 = Array.from(new Uint8Array(digest))
        .map((value) => value.toString(16).padStart(2, "0"))
        .join("");
      const clientId = `asset-${browserSuffix}`;
      const response = await fetch("/api/v1/storage/upload-batches", {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": `storage-e2e-${browserSuffix}`,
        },
        body: JSON.stringify({
          supplier_product_id: "16880001",
          items: [
            {
              client_id: clientId,
              filename: `${browserSuffix}.png`,
              content_type: "image/png",
              byte_size: data.byteLength,
              sha256,
            },
          ],
        }),
      });
      if (response.status !== 201) {
        throw new Error(`create upload failed with status ${response.status}`);
      }
      const payload = await response.json();
      const item = payload.items[0];
      return {
        batchId: payload.batch_id,
        clientId,
        objectKey: item.object_key,
        uploadUrl: item.upload_url,
        requiredHeaders: item.required_headers,
        expiresAt: item.expires_at,
        bytes: content,
      };
    },
    { suffix, content: bytes },
  );
}

export async function putUpload(
  page: Page,
  upload: UploadHandle,
  extraHeaders: Record<string, string> = {},
): Promise<BrowserResult> {
  return page.evaluate(async ({ candidate, browserExtraHeaders }) => {
    try {
      const response = await fetch(candidate.uploadUrl, {
        method: "PUT",
        headers: { ...candidate.requiredHeaders, ...browserExtraHeaders },
        body: new Uint8Array(candidate.bytes),
      });
      return { ok: response.ok, status: response.status };
    } catch {
      return { ok: false, status: null };
    }
  }, { candidate: upload, browserExtraHeaders: extraHeaders });
}

export async function refreshUpload(
  page: Page,
  upload: UploadHandle,
): Promise<UploadHandle> {
  return page.evaluate(async (candidate) => {
    const response = await fetch(
      `/api/v1/storage/upload-batches/${encodeURIComponent(candidate.batchId)}/refresh`,
      {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_ids: [candidate.clientId] }),
      },
    );
    if (!response.ok) {
      throw new Error(`refresh upload failed with status ${response.status}`);
    }
    const payload = await response.json();
    const item = payload.items[0];
    return {
      ...candidate,
      objectKey: item.object_key,
      uploadUrl: item.upload_url,
      requiredHeaders: item.required_headers,
      expiresAt: item.expires_at,
    };
  }, upload);
}

export async function confirmUpload(
  page: Page,
  upload: UploadHandle,
): Promise<BrowserResult> {
  return page.evaluate(async (candidate) => {
    const response = await fetch(
      `/api/v1/storage/upload-batches/${encodeURIComponent(candidate.batchId)}/confirm`,
      {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_ids: [candidate.clientId] }),
      },
    );
    const payload = await response.json();
    return { ok: response.ok, status: response.status, body: payload };
  }, upload);
}

export async function corruptUpload(
  page: Page,
  upload: UploadHandle,
  controlToken: string,
): Promise<void> {
  await page.evaluate(
    async ({ candidate, token }) => {
      const response = await fetch("/__storage_e2e/corrupt", {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-Storage-E2E-Control": token,
        },
        body: JSON.stringify({
          batch_id: candidate.batchId,
          client_id: candidate.clientId,
        }),
      });
      if (response.status !== 204) {
        throw new Error(`corrupt control failed with status ${response.status}`);
      }
    },
    { candidate: upload, token: controlToken },
  );
}

export async function assertNoBrowserLeak(
  page: Page,
  objectKeys: string[],
  testInfo: TestInfo,
): Promise<void> {
  const browserState = await page.evaluate(() => ({
    location: window.location.href,
    localStorage: JSON.stringify({ ...window.localStorage }),
    sessionStorage: JSON.stringify({ ...window.sessionStorage }),
    applicationConsole: [
      ...((window as typeof window & { __storageE2eConsole?: string[] })
        .__storageE2eConsole ?? []),
    ],
  }));
  const values = [
    browserState.location,
    browserState.localStorage,
    browserState.sessionStorage,
    ...browserState.applicationConsole,
  ];
  expect(testInfo.attachments).toEqual([]);
  for (const value of values) {
    expect(value).not.toContain("X-Amz-");
    for (const objectKey of objectKeys) {
      expect(value).not.toContain(objectKey);
    }
  }
}
