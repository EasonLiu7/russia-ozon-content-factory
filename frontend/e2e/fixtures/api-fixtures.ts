import type { Page, Request, Route } from "@playwright/test";

const ZERO_QUANTITIES = {
  main: 0,
  scene: 0,
  benefit: 0,
  dimension: 0,
  usage: 0,
  package: 0,
  comparison: 0,
} as const;

type SafeSku = {
  sku_id: string;
  supplier_sku_id: string;
  supplier_sku_name_zh: string;
  attributes: readonly { name_zh: string; value_zh: string }[];
  lifecycle_status: "ACTIVE";
  identity_needs_review: false;
  has_confirmed_snapshot: true;
  version: number;
  selection_status: "PENDING" | "SELECTED";
  quantities: typeof ZERO_QUANTITIES;
  insufficient_reason: null;
  requires_revalidation: false;
  blockers: readonly [];
  dimension_evidence_status: "NOT_REQUIRED";
};

export type ManagementApiController = {
  readonly listRequestCount: () => number;
  readonly assertNoUnexpectedRequests: () => void;
};

type ManagementApiFixtureOptions = {
  initialImportStatus?:
    | "UPLOADING"
    | "READY_TO_CONFIRM"
    | "QUEUED"
    | "VALIDATING"
    | "SPLITTING_SKUS"
    | "FAILED_RETRYABLE";
};

function fulfillJson(route: Route, body: unknown, status = 200) {
  return route.fulfill({
    body: JSON.stringify(body),
    contentType: "application/json",
    headers: { "X-Request-ID": "test-request-visible-reference" },
    status,
  });
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function requestJson(request: Request): Record<string, unknown> | null {
  try {
    const body = request.postDataJSON() as unknown;
    return isRecord(body) ? body : null;
  } catch {
    return null;
  }
}

function productionResult(sku: SafeSku) {
  return {
    version: sku.version,
    selection_status: sku.selection_status,
    quantities: sku.quantities,
    insufficient_reason: null,
    requires_revalidation: false,
    blockers: [],
    dimension_evidence_status: "NOT_REQUIRED",
    quantities_cleared: false,
  };
}

export async function installManagementApiFixtures(
  page: Page,
  options: ManagementApiFixtureOptions = {},
): Promise<ManagementApiController> {
  let importCreated = false;
  let listRequests = 0;
  let bluePatchCount = 0;
  const unexpectedRequests: string[] = [];
  const organizationId = "00000000-0000-0000-0000-000000000701";
  const businessSpaceId = "00000000-0000-0000-0000-000000000801";
  const skus: SafeSku[] = [
    {
      sku_id: "00000000-0000-0000-0000-000000000101",
      supplier_sku_id: "supplier-sku-blue",
      supplier_sku_name_zh: "蓝色款",
      attributes: [{ name_zh: "颜色", value_zh: "蓝色" }],
      lifecycle_status: "ACTIVE",
      identity_needs_review: false,
      has_confirmed_snapshot: true,
      version: 1,
      selection_status: "PENDING",
      quantities: { ...ZERO_QUANTITIES },
      insufficient_reason: null,
      requires_revalidation: false,
      blockers: [],
      dimension_evidence_status: "NOT_REQUIRED",
    },
    {
      sku_id: "00000000-0000-0000-0000-000000000102",
      supplier_sku_id: "supplier-sku-red",
      supplier_sku_name_zh: "红色款",
      attributes: [{ name_zh: "颜色", value_zh: "红色" }],
      lifecycle_status: "ACTIVE",
      identity_needs_review: false,
      has_confirmed_snapshot: true,
      version: 1,
      selection_status: "PENDING",
      quantities: { ...ZERO_QUANTITIES },
      insufficient_reason: null,
      requires_revalidation: false,
      blockers: [],
      dimension_evidence_status: "NOT_REQUIRED",
    },
  ];

  await page.route("**/__e2e_upload__/asset-test", async (route) => {
    if (route.request().method() !== "PUT") {
      unexpectedRequests.push("unexpected test upload method");
      await route.fulfill({ status: 405 });
      return;
    }
    await route.fulfill({ status: 200 });
  });

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const { pathname } = url;
    const method = request.method();

    if (pathname === "/api/v1/auth/login" && method === "POST") {
      await route.fulfill({ status: 204 });
      return;
    }
    if (pathname === "/api/v1/auth/me" && method === "GET") {
      await fulfillJson(route, {
        account_id: "00000000-0000-0000-0000-000000000001",
        default_organization_id: organizationId,
        email: "operator@example.test",
        roles: ["operator"],
        capabilities: [
          "import:create",
          "member:manage",
          "product:read",
          "sku:configure",
          "audit:read",
        ],
        organizations: [
          {
            id: organizationId,
            name: "受控测试组织",
            slug: "controlled-org",
            role: "operator",
            capabilities: [
              "import:create",
              "member:manage",
              "product:read",
              "sku:configure",
              "audit:read",
            ],
            business_spaces: [
              {
                id: businessSpaceId,
                name: "俄罗斯 / Ozon",
                slug: "russia-ozon",
                platform_code: "ozon",
              },
            ],
          },
        ],
      });
      return;
    }
    if (
      request.headers()["x-organization-id"] !== organizationId ||
      request.headers()["x-business-space-id"] !== businessSpaceId
    ) {
      unexpectedRequests.push(`${method} ${pathname} missing tenant headers`);
      await fulfillJson(
        route,
        { code: "TEST_TENANT_HEADER_MISSING", message: "测试租户请求头缺失" },
        400,
      );
      return;
    }
    if (
      pathname === "/api/v1/organizations/current/members" &&
      method === "GET"
    ) {
      await fulfillJson(route, []);
      return;
    }
    if (
      pathname === "/api/v1/organizations/current/invitations" &&
      method === "GET"
    ) {
      await fulfillJson(route, []);
      return;
    }
    if (pathname === "/api/v1/imports" && method === "GET") {
      listRequests += 1;
      const initialActiveItem = options.initialImportStatus
        ? [
            {
              id: "00000000-0000-0000-0000-000000000202",
              status: options.initialImportStatus,
              supplier_product_id: "16880002",
              title_zh: "轮询状态测试商品",
              declared_asset_count: 1,
              declared_sku_count: 1,
              snapshot_id: null,
              source_product_id: null,
              retry_count: 0,
              next_retry_at: null,
              error_code: null,
              last_error_request_id: null,
              created_at: "2026-07-27T00:00:00Z",
              updated_at: "2026-07-27T00:00:01Z",
            },
          ]
        : [];
      await fulfillJson(route, {
        items: importCreated
          ? [
              {
                id: "00000000-0000-0000-0000-000000000201",
                status: "SUCCEEDED",
                supplier_product_id: "16880001",
                title_zh: "受控测试商品",
                declared_asset_count: 1,
                declared_sku_count: 2,
                snapshot_id: "00000000-0000-0000-0000-000000000301",
                source_product_id:
                  "00000000-0000-0000-0000-000000000401",
                retry_count: 0,
                next_retry_at: null,
                error_code: null,
                last_error_request_id: null,
                created_at: "2026-07-27T00:00:00Z",
                updated_at: "2026-07-27T00:00:01Z",
              },
            ]
          : initialActiveItem,
        next_cursor: null,
      });
      return;
    }
    if (
      pathname === "/api/v1/storage/upload-batches" &&
      method === "POST"
    ) {
      const body = requestJson(request);
      if (body?.supplier_product_id !== "16880001") {
        unexpectedRequests.push(
          "POST /api/v1/storage/upload-batches source contract mismatch",
        );
        await fulfillJson(
          route,
          {
            code: "TEST_SOURCE_CONTRACT_MISMATCH",
            message: "测试来源契约不匹配",
          },
          422,
        );
        return;
      }
      await fulfillJson(route, {
        batch_id: "00000000-0000-0000-0000-000000000501",
        snapshot_id: "00000000-0000-0000-0000-000000000301",
        status: "open",
        cleanup_after: "2026-07-27T01:00:00Z",
        items: [
          {
            client_id: "asset-test-1",
            checksum_sha256_base64: "test-checksum-placeholder",
            status: "pending",
            upload_url: "/__e2e_upload__/asset-test",
            required_headers: {
              "Content-Type": "image/jpeg",
              "If-None-Match": "*",
            },
            expires_at: "2026-07-27T00:15:00Z",
          },
        ],
      });
      return;
    }
    if (
      pathname ===
        "/api/v1/storage/upload-batches/00000000-0000-0000-0000-000000000501/confirm" &&
      method === "POST"
    ) {
      await fulfillJson(route, {
        batch_id: "00000000-0000-0000-0000-000000000501",
        snapshot_id: "00000000-0000-0000-0000-000000000301",
        status: "confirmed",
        cleanup_after: "2026-07-27T01:00:00Z",
        items: [
          {
            client_id: "asset-test-1",
            checksum_sha256_base64: "test-checksum-placeholder",
            status: "confirmed",
            result: "confirmed",
          },
        ],
      });
      return;
    }
    if (pathname === "/api/v1/imports" && method === "POST") {
      const body = requestJson(request);
      const manifestBody = isRecord(body?.manifest) ? body.manifest : null;
      const source = isRecord(manifestBody?.source)
        ? manifestBody.source
        : null;
      if (
        body?.upload_batch_id !==
          "00000000-0000-0000-0000-000000000501" ||
        source?.platform !== "1688" ||
        source?.product_url !==
          "https://detail.1688.com/offer/16880001.html" ||
        source?.supplier_product_id !== "16880001" ||
        source?.captured_at !== "2026-07-27T00:00:00Z"
      ) {
        unexpectedRequests.push("POST /api/v1/imports source contract mismatch");
        await fulfillJson(
          route,
          {
            code: "TEST_SOURCE_CONTRACT_MISMATCH",
            message: "测试来源契约不匹配",
          },
          422,
        );
        return;
      }
      importCreated = true;
      await fulfillJson(route, {
        id: "00000000-0000-0000-0000-000000000201",
        status: "READY_TO_CONFIRM",
        status_url:
          "/api/v1/imports/00000000-0000-0000-0000-000000000201",
        retry_count: 0,
        created_at: "2026-07-27T00:00:00Z",
        updated_at: "2026-07-27T00:00:00Z",
      });
      return;
    }
    if (
      pathname ===
        "/api/v1/imports/00000000-0000-0000-0000-000000000201/confirm" &&
      method === "POST"
    ) {
      await fulfillJson(route, {
        id: "00000000-0000-0000-0000-000000000201",
        status: "QUEUED",
        status_url:
          "/api/v1/imports/00000000-0000-0000-0000-000000000201",
        retry_count: 0,
        created_at: "2026-07-27T00:00:00Z",
        updated_at: "2026-07-27T00:00:01Z",
      });
      return;
    }
    if (
      pathname ===
        "/api/v1/products/00000000-0000-0000-0000-000000000401/skus" &&
      method === "GET"
    ) {
      await fulfillJson(route, {
        product_id: "00000000-0000-0000-0000-000000000401",
        skus,
      });
      return;
    }
    if (
      pathname ===
        "/api/v1/skus/00000000-0000-0000-0000-000000000101/production-config" &&
      method === "PATCH"
    ) {
      bluePatchCount += 1;
      if (bluePatchCount === 1) {
        skus[0] = {
          ...skus[0],
          version: 2,
          selection_status: "SELECTED",
          quantities: { ...ZERO_QUANTITIES, main: 1 },
        };
        await fulfillJson(route, productionResult(skus[0]));
        return;
      }
      skus[0] = { ...skus[0], version: 4 };
      await fulfillJson(
        route,
        {
          code: "SKU_CONFIG_VERSION_CONFLICT",
          message: "测试夹具模拟并发冲突",
          current_version: 3,
        },
        409,
      );
      return;
    }
    if (
      pathname === "/api/v1/skus/batch-production-config" &&
      method === "POST"
    ) {
      skus[1] = {
        ...skus[1],
        version: 2,
        selection_status: "SELECTED",
        quantities: { ...ZERO_QUANTITIES, main: 2 },
      };
      await fulfillJson(route, {
        items: [
          {
            sku_id: skus[1].sku_id,
            status: "SUCCEEDED",
            result: productionResult(skus[1]),
            error_code: null,
            current_version: null,
          },
        ],
      });
      return;
    }
    if (pathname === "/api/v1/audit-events" && method === "GET") {
      const entityType = url.searchParams.get("entity_type");
      const isImport = entityType === "import_job";
      await fulfillJson(route, {
        items: isImport
          ? [
              {
                id: "00000000-0000-0000-0000-000000000601",
                action: "imports.job.created",
                entity_type: "import_job",
                entity_id:
                  "00000000-0000-0000-0000-000000000201",
                request_id: "test-request-import-created",
                before_digest: null,
                after_digest: null,
                context: { status: "DRAFT" },
                created_at: "2026-07-27T00:00:00Z",
              },
              {
                id: "00000000-0000-0000-0000-000000000602",
                action: "imports.job.confirmed",
                entity_type: "import_job",
                entity_id:
                  "00000000-0000-0000-0000-000000000201",
                request_id: "test-request-import-confirmed",
                before_digest: null,
                after_digest: null,
                context: { status: "QUEUED", dispatch_generation: 1 },
                created_at: "2026-07-27T00:00:01Z",
              },
            ]
          : [
              {
                id: "00000000-0000-0000-0000-000000000603",
                action: "production.config.updated",
                entity_type: "sku_production_config",
                entity_id:
                  "00000000-0000-0000-0000-000000000101",
                request_id: "test-request-production-updated",
                before_digest: null,
                after_digest: null,
                context: {
                  previous_selection_status: "PENDING",
                  selection_status: "SELECTED",
                  previous_version: 1,
                  version: 2,
                  quantities: { ...ZERO_QUANTITIES, main: 1 },
                  quantities_cleared: false,
                },
                created_at: "2026-07-27T00:00:02Z",
              },
            ],
        next_cursor: null,
      });
      return;
    }

    unexpectedRequests.push(`${method} ${pathname}`);
    await fulfillJson(
      route,
      { code: "TEST_ROUTE_MISSING", message: "测试路由未配置" },
      500,
    );
  });

  return {
    listRequestCount: () => listRequests,
    assertNoUnexpectedRequests: () => {
      if (unexpectedRequests.length > 0) {
        throw new Error(
          `受控 API 出现未声明请求：${unexpectedRequests.join(", ")}`,
        );
      }
    },
  };
}
