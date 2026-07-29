import { expect, test, type Page } from "@playwright/test";

import {
  stagingCredentials,
  stagingFixtures,
  type StagingImportFixture,
} from "./fixtures/stagingAcceptanceFixture";

type ApiResult = {
  body: Record<string, unknown> | null;
  status: number;
};

const zeroQuantities = {
  main: 0,
  scene: 0,
  benefit: 0,
  dimension: 0,
  usage: 0,
  package: 0,
  comparison: 0,
};

async function api(
  page: Page,
  path: string,
  init: {
    body?: unknown;
    headers?: Record<string, string>;
    method?: string;
  } = {},
): Promise<ApiResult> {
  return page.evaluate(
    async ({ requestPath, requestInit }) => {
      const response = await fetch(requestPath, {
        credentials: "same-origin",
        method: requestInit.method ?? "GET",
        headers: {
          ...(requestInit.body === undefined
            ? {}
            : { "Content-Type": "application/json" }),
          ...requestInit.headers,
        },
        body:
          requestInit.body === undefined
            ? undefined
            : JSON.stringify(requestInit.body),
      });
      const text = await response.text();
      return {
        body: text ? (JSON.parse(text) as Record<string, unknown>) : null,
        status: response.status,
      };
    },
    { requestInit: init, requestPath: path },
  );
}

async function login(page: Page) {
  const credentials = stagingCredentials();
  await page.goto("/login");
  await page.getByLabel("邮箱").fill(credentials.email);
  await page.getByLabel("密码").fill(credentials.password);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(
    page.getByRole("heading", { name: "自有商品导入" }),
  ).toBeVisible();
  await expect(page.getByLabel("当前业务空间")).toContainText("俄罗斯 / Ozon");
}

async function importFixture(page: Page, fixture: StagingImportFixture) {
  await page.getByRole("button", { name: "新建自有商品导入" }).click();
  await page.getByLabel("选择商品清单 JSON").setInputFiles({
    name: `${fixture.title}.json`,
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(fixture.manifest), "utf8"),
  });
  await page.getByLabel("选择商品素材文件").setInputFiles(fixture.assets);
  await page.getByRole("button", { name: "开始导入" }).click();
  await expect(page.getByText(fixture.title, { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  await expect
    .poll(
      async () => {
        const result = await api(page, "/api/v1/imports?limit=20");
        const items = (result.body?.items ?? []) as Array<Record<string, unknown>>;
        return items.find((item) => item.title_zh === fixture.title)?.status;
      },
      { timeout: 120_000 },
    )
    .toBe("SUCCEEDED");
}

function importByTitle(
  body: Record<string, unknown> | null,
  title: string,
): Record<string, unknown> {
  const items = (body?.items ?? []) as Array<Record<string, unknown>>;
  const item = items.find((candidate) => candidate.title_zh === title);
  if (!item) {
    throw new Error(`import result not found for ${title}`);
  }
  return item;
}

test.describe("@staging Hostinger isolated acceptance", () => {
  test.setTimeout(240_000);

  test("real Chromium validates imports, idempotency, conflicts, dimensions and audit", async ({
    page,
  }) => {
    const fixtures = stagingFixtures();
    const consoleErrors: string[] = [];
    page.on("console", (message) => {
      if (message.type() === "error") {
        consoleErrors.push(message.text());
      }
    });

    await login(page);
    await importFixture(page, fixtures.multiSku);
    await importFixture(page, fixtures.missingDimensions);

    const imports = await api(page, "/api/v1/imports?limit=20");
    expect(imports.status).toBe(200);
    const multiImport = importByTitle(imports.body, fixtures.multiSku.title);
    const missingImport = importByTitle(
      imports.body,
      fixtures.missingDimensions.title,
    );
    expect(multiImport.status).toBe("SUCCEEDED");
    expect(missingImport.status).toBe("SUCCEEDED");

    const multiProductId = String(multiImport.source_product_id);
    const multiSkusResult = await api(
      page,
      `/api/v1/products/${multiProductId}/skus`,
    );
    expect(multiSkusResult.status).toBe(200);
    const multiSkus = (multiSkusResult.body?.skus ?? []) as Array<
      Record<string, unknown>
    >;
    expect(multiSkus).toHaveLength(4);
    const selectedSku = multiSkus[0];
    const unselectedSku = multiSkus[3];
    const selectedBody = {
      expected_version: selectedSku.version,
      selection_status: "SELECTED",
      quantities: { ...zeroQuantities, main: 1 },
      insufficient_reason: null,
    };
    const selectedKey = `t09-selected-${crypto.randomUUID()}`;
    const selected = await api(
      page,
      `/api/v1/skus/${selectedSku.sku_id}/production-config`,
      {
        body: selectedBody,
        headers: { "Idempotency-Key": selectedKey },
        method: "PATCH",
      },
    );
    expect(selected.status, JSON.stringify(selected.body)).toBe(200);

    const replay = await api(
      page,
      `/api/v1/skus/${selectedSku.sku_id}/production-config`,
      {
        body: selectedBody,
        headers: { "Idempotency-Key": selectedKey },
        method: "PATCH",
      },
    );
    expect(replay.status).toBe(200);
    expect(replay.body?.version).toBe(selected.body?.version);

    const reused = await api(
      page,
      `/api/v1/skus/${selectedSku.sku_id}/production-config`,
      {
        body: {
          ...selectedBody,
          quantities: { ...zeroQuantities, main: 2 },
        },
        headers: { "Idempotency-Key": selectedKey },
        method: "PATCH",
      },
    );
    expect(reused.status).toBe(409);
    expect(reused.body?.code).toBe("SKU_CONFIG_IDEMPOTENCY_KEY_REUSED");

    const stale = await api(
      page,
      `/api/v1/skus/${selectedSku.sku_id}/production-config`,
      {
        body: selectedBody,
        headers: { "Idempotency-Key": `t09-stale-${crypto.randomUUID()}` },
        method: "PATCH",
      },
    );
    expect(stale.status).toBe(409);
    expect(stale.body?.code).toBe("SKU_CONFIG_VERSION_CONFLICT");

    const unselected = await api(
      page,
      `/api/v1/skus/${unselectedSku.sku_id}/production-config`,
      {
        body: {
          expected_version: unselectedSku.version,
          selection_status: "NOT_SELECTED",
          quantities: zeroQuantities,
          insufficient_reason: null,
        },
        headers: {
          "Idempotency-Key": `t09-unselected-${crypto.randomUUID()}`,
        },
        method: "PATCH",
      },
    );
    expect(unselected.status).toBe(200);
    expect(unselected.body?.quantities).toEqual(zeroQuantities);

    const missingProductId = String(missingImport.source_product_id);
    const missingSkusResult = await api(
      page,
      `/api/v1/products/${missingProductId}/skus`,
    );
    const missingSku = (
      (missingSkusResult.body?.skus ?? []) as Array<Record<string, unknown>>
    )[0];
    const dimensionBlocked = await api(
      page,
      `/api/v1/skus/${missingSku.sku_id}/production-config`,
      {
        body: {
          expected_version: missingSku.version,
          selection_status: "SELECTED",
          quantities: { ...zeroQuantities, dimension: 1 },
          insufficient_reason: null,
        },
        headers: {
          "Idempotency-Key": `t09-dimension-${crypto.randomUUID()}`,
        },
        method: "PATCH",
      },
    );
    expect(dimensionBlocked.status).toBe(422);
    expect(dimensionBlocked.body?.code).toBe(
      "SKU_CONFIG_DIMENSION_EVIDENCE_REQUIRED",
    );

    const audit = await api(
      page,
      `/api/v1/audit-events?entity_type=sku_production_config&entity_id=${selectedSku.sku_id}&limit=20`,
    );
    expect(audit.status).toBe(200);
    const auditItems = (audit.body?.items ?? []) as Array<Record<string, unknown>>;
    expect(auditItems.some((item) => item.action === "production.config.updated")).toBe(
      true,
    );
    expect(JSON.stringify(audit.body)).not.toContain("password");
    expect(JSON.stringify(audit.body)).not.toContain("object_key");

    expect(await page.evaluate(() => localStorage.length)).toBe(0);
    expect(await page.evaluate(() => sessionStorage.length)).toBe(0);
    expect(
      consoleErrors.filter(
        (message) => !message.includes("409") && !message.includes("422"),
      ),
    ).toEqual([]);
  });
});
