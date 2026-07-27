import { expect, test } from "@playwright/test";

import {
  assertNoBrowserLeak,
  confirmUpload,
  corruptUpload,
  createUpload,
  installApplicationConsoleCapture,
  openStorageApp,
  putUpload,
  refreshUpload,
  type UploadHandle,
} from "./fixtures/storageUploadFixture";

const ALLOWED_ORIGIN = "http://127.0.0.1:18080";
const DISALLOWED_ORIGIN = "http://127.0.0.1:18081";

test.describe("@storage @real-storage real browser object storage gate", () => {
  test.setTimeout(45_000);

  test("allowed origin uploads and confirms without a required Content-Length header", async ({
    page,
  }, testInfo) => {
    await installApplicationConsoleCapture(page);
    await openStorageApp(page);
    const upload = await createUpload(page, "allowed");

    expect(Object.keys(upload.requiredHeaders).map((name) => name.toLowerCase())).not.toContain(
      "content-length",
    );
    expect(await putUpload(page, upload)).toEqual({ ok: true, status: 200 });
    const confirmed = await confirmUpload(page, upload);
    expect(confirmed.status).toBe(200);
    expect(confirmed.body?.status).toBe("confirmed");
    expect((confirmed.body?.items as Array<Record<string, unknown>>)[0]?.result).toBe(
      "confirmed",
    );
    await assertNoBrowserLeak(page, [upload.objectKey], testInfo);
  });

  test("disallowed origin fails CORS and confirm remains object_not_found", async ({
    page,
  }, testInfo) => {
    await installApplicationConsoleCapture(page);
    await openStorageApp(page);
    const upload = await createUpload(page, "wrong-origin");
    expect(
      await putUpload(page, upload, { "X-Storage-E2E-Forbidden": "1" }),
    ).toEqual({ ok: false, status: null });
    await openStorageApp(page, DISALLOWED_ORIGIN);

    expect(await putUpload(page, upload)).toEqual({ ok: false, status: null });
    await openStorageApp(page, ALLOWED_ORIGIN);
    const confirmed = await confirmUpload(page, upload);
    expect(confirmed.status).toBe(200);
    expect((confirmed.body?.items as Array<Record<string, unknown>>)[0]?.result).toBe(
      "object_not_found",
    );
    await assertNoBrowserLeak(page, [upload.objectKey], testInfo);
  });

  test("the same signed URL cannot overwrite its first object", async ({ page }, testInfo) => {
    await installApplicationConsoleCapture(page);
    await openStorageApp(page);
    const upload = await createUpload(page, "non-overwrite");

    expect(await putUpload(page, upload)).toEqual({ ok: true, status: 200 });
    const second = await putUpload(page, {
      ...upload,
      bytes: upload.bytes.map((value, index) => (index === 0 ? value ^ 1 : value)),
    });
    expect(second.ok).toBe(false);
    expect(second.status).toBe(412);
    expect((await confirmUpload(page, upload)).status).toBe(200);
    await assertNoBrowserLeak(page, [upload.objectKey], testInfo);
  });

  test("an expired URL fails after wall clock expiry and refresh succeeds", async ({
    page,
  }, testInfo) => {
    await installApplicationConsoleCapture(page);
    await openStorageApp(page);
    const upload = await createUpload(page, "expires");
    const waitMilliseconds = Math.max(
      0,
      new Date(upload.expiresAt).getTime() - Date.now() + 1_500,
    );
    await new Promise((resolve) => setTimeout(resolve, waitMilliseconds));

    const expired = await putUpload(page, upload);
    expect(expired.ok).toBe(false);
    const refreshed = await refreshUpload(page, upload);
    expect(refreshed.uploadUrl).not.toBe(upload.uploadUrl);
    expect(await putUpload(page, refreshed)).toEqual({ ok: true, status: 200 });
    expect((await confirmUpload(page, refreshed)).status).toBe(200);
    await assertNoBrowserLeak(page, [upload.objectKey], testInfo);
  });

  test("real internal HEAD rejects an object with different integrity metadata", async ({
    page,
  }, testInfo) => {
    await installApplicationConsoleCapture(page);
    const controlToken = process.env.STORAGE_E2E_CONTROL_TOKEN;
    expect(controlToken, "storage gate control token must be generated at runtime").toBeTruthy();
    await openStorageApp(page);
    const upload = await createUpload(page, "integrity");

    await corruptUpload(page, upload, controlToken!);
    const confirmed = await confirmUpload(page, upload);
    expect(confirmed.status).toBe(409);
    expect(confirmed.body).toEqual({
      code: "UPLOAD_OBJECT_CONFLICT",
      message: "上传对象与已有内容冲突",
    });
    await assertNoBrowserLeak(page, [upload.objectKey], testInfo);
  });
});
