import type { Page, Route } from "@playwright/test";

const organizationId = "00000000-0000-0000-0000-000000000701";
const businessSpaceId = "00000000-0000-0000-0000-000000000801";
const masterProductId = "00000000-0000-0000-0000-000000001001";
const catalogProductId = "00000000-0000-0000-0000-000000001002";
const listingPackageId = "00000000-0000-0000-0000-000000001003";

function fulfillJson(route: Route, body: unknown, status = 200) {
  return route.fulfill({
    body: JSON.stringify(body),
    contentType: "application/json",
    status,
  });
}

const product: Record<string, any> = {
  id: masterProductId,
  product_code: "GX-1688-ORGANIZER",
  name: "旅行收纳袋六件套",
  brand: "光序",
  default_language: "zh-CN",
  status: "ACTIVE",
  row_version: 3,
  catalog_product_id: catalogProductId,
  variants: [
    { id: "00000000-0000-0000-0000-000000001011", sku_code: "GX-ORG-BLUE", option_values: { 颜色: "蓝色" }, barcode: null, status: "ACTIVE" },
    { id: "00000000-0000-0000-0000-000000001012", sku_code: "GX-ORG-GRAY", option_values: { 颜色: "灰色" }, barcode: null, status: "ACTIVE" },
  ],
  sources: [
    { id: "00000000-0000-0000-0000-000000001021", source_type: "1688", external_id: "offer-primary", url: "https://detail.1688.com/offer/1.html", supplier_name: "义乌收纳用品厂", is_primary: true, purchase_price: "18.50", currency: "CNY", source_snapshot: { source_product_id: catalogProductId, source_title: "旅行收纳袋六件套", success_rate: 0.98, differences: [] }, business_data: { title: "旅行收纳袋六件套", weight_g: "350", images: ["https://placehold.co/96x96/png"], specifications: { material: "Oxford cloth" } }, priority: 1, row_version: 1 },
    { id: "00000000-0000-0000-0000-000000001022", source_type: "1688", external_id: "offer-backup", url: "https://detail.1688.com/offer/2.html", supplier_name: "金华箱包供应商", is_primary: false, purchase_price: "17.90", currency: "CNY", source_snapshot: { success_rate: 0.96, differences: [{ field: "price", before: "17.50", after: "17.90" }] }, priority: 2 },
  ],
  platform_mappings: [{ platform: "OZON", category_id: "17028922", type_id: "17028923", attributes: { values: { "85": "光序" }, required_attribute_ids: ["85"], contract: [{ id: "85", name: "品牌", is_required: true, is_collection: false }], real_validation: { validated: true, external_write: false } }, packaging: { weight_g: 350 }, compliance: {}, rule_version: "ozon-live-v1", updated_at: "2026-08-01T00:00:00Z" }],
  pricing_quotes: [{ id: "00000000-0000-0000-0000-000000001031", variant_id: "00000000-0000-0000-0000-000000001011", platform: "OZON", currency: "RUB", recommended_price: "699.00", calculation: { evaluated_sale_price: "699", purchase_cost: "240", platform_fee: "104.85", logistics_cost: "90", margin_amount: "174.15", margin_rate: "0.2491", minimum_margin_rate: "0.10" }, gate: { passed: true, blockers: [] }, created_at: "2026-08-01T00:00:00Z" }],
  revisions: [{ id: "revision-1", revision_type: "PLATFORM_MAPPING_UPDATED", snapshot: {} }],
  readiness: { has_primary_source: true, mapped_platforms: ["OZON"], listing_ready: true },
  production_summary: {
    identity: { thumbnail_url: "https://placehold.co/96x96/png", image_state: "AVAILABLE", source_title: "旅行收纳袋六件套", source_platform: "1688", supplier_name: "义乌收纳用品厂", variant_summary: "蓝色 / 灰色" },
    stage: "DRY_RUN",
    stage_label: "刊登预检",
    blockers: [],
    next_action: { code: "RUN_DRY_RUN", label: "运行 Ozon Dry-run" },
    metrics: { sku_count: 2, source_count: 2, backup_source_count: 1, attribute_completion: 100, latest_margin_rate: "0.2491" },
    assignee: "operator@example.test",
  },
};

const listingPackage = {
  id: listingPackageId,
  product_id: masterProductId,
  platform: "OZON",
  status: "FROZEN",
  validation: { blockers: [] },
  payload: { title: "Набор дорожных органайзеров", description: "Комплект для удобной организации багажа.", bullet_points: ["Легкий", "Прочный"], image_urls: ["https://placehold.co/1000x1000/png"], variants: [{ offer_id: "GX-ORG-BLUE" }], category_id: "17028922", type_id: "17028923" },
  dependency_snapshot: { product_version: 3, mapping_version: "ozon-live-v1", pricing_quote_ids: ["00000000-0000-0000-0000-000000001031"], content_package_id: "content-package-1", image_package_ids: ["image-package-1"] },
  digest: "a".repeat(64),
  frozen_at: "2026-08-01T00:00:00Z",
  created_at: "2026-08-01T00:00:00Z",
  external_write: false,
};

export async function installP1S02ApiFixture(page: Page) {
  const unexpectedRequests: string[] = [];
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const { pathname } = url;
    const method = request.method();
    if (pathname === "/api/v1/auth/login" && method === "POST") return route.fulfill({ status: 204 });
    if (pathname === "/api/v1/auth/me" && method === "GET") {
      return fulfillJson(route, {
        account_id: "00000000-0000-0000-0000-000000000001",
        default_organization_id: organizationId,
        email: "operator@example.test",
        roles: ["owner"],
        capabilities: ["import:create", "product:read", "sku:configure", "content:edit", "audit:read"],
        organizations: [{ id: organizationId, name: "光序内部组织", slug: "controlled-org", role: "owner", capabilities: ["import:create", "product:read", "sku:configure", "content:edit", "audit:read"], business_spaces: [{ id: businessSpaceId, name: "俄罗斯 / Ozon", slug: "russia-ozon", platform_code: "ozon" }] }],
      });
    }
    if (pathname === "/api/v1/imports" && method === "GET") return fulfillJson(route, { items: [], next_cursor: null });
    if (pathname === "/api/v1/merchandising/products" && method === "GET") return fulfillJson(route, { items: [product], total: 1 });
    if (pathname === `/api/v1/merchandising/products/${masterProductId}` && method === "GET") return fulfillJson(route, product);
    if (pathname === `/api/v1/merchandising/products/${masterProductId}/automation-runs` && method === "POST") {
      product.row_version += 1;
      product.automation = {
        content_status: "GENERATED",
        image_status: "QUEUED",
        source_title: "旅行收纳袋六件套",
        source_images: ["https://placehold.co/96x96/png"],
        title: "Набор дорожных органайзеров",
        bullet_points: ["Прочный материал", "Удобное хранение"],
        description: "Набор органайзеров для багажа и домашнего хранения.",
        image_urls: ["https://placehold.co/1000x1000/png"],
        steps: {
          SOURCE_NORMALIZATION: { status: "COMPLETED" },
          CATEGORY_SUGGESTION: { status: "NEEDS_REVIEW" },
          CONTENT_GENERATION: { status: "COMPLETED" },
          IMAGE_GENERATION: { status: "QUEUED", job_id: "image-job-1" },
          PRICING: { status: "WAITING_INPUT" },
        },
      };
      return fulfillJson(route, { row_version: product.row_version, automation: product.automation, automation_run: { id: "automation-run-1" }, external_write: false });
    }
    if (pathname === "/api/v1/merchandising/pricing/policies/OZON" && method === "GET") return fulfillJson(route, { id: "policy-1", platform: "OZON", name: "Ozon 俄罗斯标准策略", settings: { exchange_rate: "12.5", platform_fee_rate: "0.15", target_margin_rate: "0.20" }, row_version: 1, updated_at: "2026-08-01T00:00:00Z" });
    if (pathname === "/api/v1/merchandising/pricing/shipping-rates" && method === "GET") return fulfillJson(route, { items: [{ id: "rate-1", platform: "OZON", route_code: "RU-ECO", name: "俄罗斯经济线路", settings: { base_cost: "75" }, enabled: true, row_version: 1 }], total: 1 });
    if (pathname === "/api/v1/merchandising/products/intake-candidates" && method === "GET") return fulfillJson(route, { items: [{ source_product_id: "source-product-1", snapshot_id: "snapshot-1", supplier_product_id: "16880001", url: "https://detail.1688.com/offer/1.html", title: "真实 1688 收纳袋来源", sku_count: 2, confirmed_at: "2026-08-01T00:00:00Z", claimed: false }], total: 1 });
    if (pathname === "/api/v1/merchandising/listing-packages" && method === "GET") return fulfillJson(route, { items: [listingPackage], total: 1 });
    if (/^\/api\/v1\/merchandising\/variants\/[^/]+\/pricing-quotes$/u.test(pathname) && method === "POST") return fulfillJson(route, { recommended_price: "699.00", calculation: { evaluated_sale_price: "699", purchase_cost_target: "240", platform_fee: "104.85", logistics_cost: "90", total_fixed_cost_target: "434.85", profit: "174.15", margin_rate: "0.2491", minimum_margin_rate: "0.10" }, gate: { passed: true, blockers: [] } }, 201);
    if (pathname === `/api/v1/products/${catalogProductId}/content-drafts` && method === "GET") return fulfillJson(route, [{ id: "content-draft-1", product_id: catalogProductId, fact_package_id: "fact-1", fact_package_version: 2, version: 2, language: "ru-RU", provider_mode: "AI", prompt_version: "p1", title: "Набор дорожных органайзеров", bullets: ["Легкий", "Прочный"], description: "Комплект для багажа", specifications: {}, blockers: [], status: "APPROVED", row_version: 2 }]);
    if (pathname === `/api/v1/products/${catalogProductId}/fact-packages` && method === "GET") return fulfillJson(route, [{ id: "fact-package-1", product_id: catalogProductId, version: 2, digest: "e".repeat(64), fact_count: 12, payload: { title: "旅行收纳袋六件套" } }]);
    if (pathname === `/api/v1/products/${catalogProductId}/content-packages` && method === "GET") return fulfillJson(route, [{ id: "content-package-1", product_id: catalogProductId, content_draft_id: "content-draft-1", content_draft_version: 2, digest: "b".repeat(64), payload: { title: "Набор дорожных органайзеров", bullets: ["Легкий"], description: "Комплект для багажа" } }]);
    if (pathname === "/api/v1/image-generation/provider-status" && method === "GET") return fulfillJson(route, { enabled: true, configured: true, model: "gpt-image-2", profile: "test", external_calls_allowed: false });
    if (pathname === `/api/v1/products/${catalogProductId}/image-generation-jobs` && method === "GET") return fulfillJson(route, [{ id: "image-job-1", image_type: "MAIN", quantity: 1, prompt: "white background", size: "1024x1024", quality: "medium", estimated_cost_microunits: 70000, price_currency: "CNY", status: "FAILED", failure_code: "PROVIDER_TIMEOUT" }]);
    if (pathname === `/api/v1/products/${catalogProductId}/image-assets` && method === "GET") return fulfillJson(route, [{ id: "image-asset-1", generation_job_id: "image-job-1", version: 2, sha256_hex: "c".repeat(64), byte_size: 1024, width_px: 1024, height_px: 1024, quality_findings: [], quality_passed: true, status: "APPROVED", row_version: 2 }]);
    if (pathname === `/api/v1/products/${catalogProductId}/image-packages` && method === "GET") return fulfillJson(route, [{ id: "image-package-1", image_asset_id: "image-asset-1", digest: "d".repeat(64), payload: { image_type: "MAIN", url: "https://placehold.co/1000x1000/png" }, external_write: false }]);
    if (pathname === `/api/v1/merchandising/listing-packages/${listingPackageId}/ozon-dry-run` && method === "POST") return fulfillJson(route, { mode: "DRY_RUN", status: "READY", field_results: [{ field: "category_id", passed: true, code: "OK", severity: "INFO" }, { field: "attributes.85", passed: true, code: "OK", severity: "INFO" }], external_write: false, write_endpoint_calls: 0 });
    unexpectedRequests.push(`${method} ${pathname}`);
    return fulfillJson(route, { code: "UNEXPECTED_E2E_REQUEST", message: "未声明的 P1-S02 E2E 请求" }, 501);
  });
  return {
    assertNoUnexpectedRequests() {
      if (unexpectedRequests.length) throw new Error(`出现未声明请求：${unexpectedRequests.join(", ")}`);
    },
  };
}
