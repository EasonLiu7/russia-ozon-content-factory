import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

type ManifestAsset = {
  client_id: string;
  filename: string;
  content_type: string;
  byte_size: number;
  sha256: string;
};

type Manifest = {
  product: { title_zh: string };
  skus: Array<{ supplier_sku_id?: string }>;
  source: {
    product_url: string;
    supplier_product_id: string;
  };
  assets: ManifestAsset[];
  [key: string]: unknown;
};

export type StagingAsset = {
  buffer: Buffer;
  mimeType: string;
  name: string;
};

export type StagingImportFixture = {
  assets: StagingAsset[];
  manifest: Manifest;
  title: string;
};

const fixtureRoot = fileURLToPath(
  new URL("../../../backend/tests/fixtures/imports/", import.meta.url),
);

function loadFixture(
  filename: "multi_sku_product.json" | "missing_dimensions.json",
): StagingImportFixture {
  const runId = process.env.STAGING_ACCEPTANCE_RUN_ID;
  if (!runId) {
    throw new Error("STAGING_ACCEPTANCE_RUN_ID must be injected at runtime");
  }
  const identityDigest = createHash("sha256").update(`${runId}:${filename}`).digest();
  const identitySuffix = identityDigest.toString("hex").slice(0, 12);
  const supplierProductId = `9${identityDigest.readUIntBE(0, 6).toString()}`;
  const manifest = JSON.parse(
    readFileSync(`${fixtureRoot}/${filename}`, "utf8"),
  ) as Manifest;
  manifest.product.title_zh = `${manifest.product.title_zh} [${identitySuffix}]`;
  manifest.source.supplier_product_id = supplierProductId;
  manifest.source.product_url = `https://detail.1688.com/offer/${supplierProductId}.html`;
  manifest.skus.forEach((sku) => {
    if (sku.supplier_sku_id) {
      sku.supplier_sku_id = `${sku.supplier_sku_id}-${identitySuffix}`;
    }
  });
  const assets = manifest.assets.map((asset) => {
    const buffer = Buffer.from(`t09-${asset.client_id}-synthetic-image`, "utf8");
    asset.byte_size = buffer.byteLength;
    asset.sha256 = createHash("sha256").update(buffer).digest("hex");
    return {
      buffer,
      mimeType: asset.content_type,
      name: asset.filename,
    };
  });
  return {
    assets,
    manifest,
    title: manifest.product.title_zh,
  };
}

export function stagingFixtures() {
  return {
    missingDimensions: loadFixture("missing_dimensions.json"),
    multiSku: loadFixture("multi_sku_product.json"),
  };
}

export function stagingCredentials() {
  const email = process.env.STAGING_ADMIN_EMAIL;
  const password = process.env.STAGING_ADMIN_PASSWORD;
  if (!email || !password) {
    throw new Error("staging credentials must be injected at runtime");
  }
  return { email, password };
}
