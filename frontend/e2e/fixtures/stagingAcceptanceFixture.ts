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
  const manifest = JSON.parse(
    readFileSync(`${fixtureRoot}/${filename}`, "utf8"),
  ) as Manifest;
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
