import { hashFilesWithLimit } from "./hashing";
import {
  IMPORT_FILE_LIMITS,
  type ImportAssetContentType,
  type ImportAssetKind,
  type ImportFilesPreflightOptions,
  type ImportFilesPreflightResult,
  type ImportManifestAsset,
  type ImportManifestCandidate,
  type ImportManifestSku,
} from "./types";

export type ImportPreflightErrorCode =
  | "JSON_INVALID"
  | "MANIFEST_TOP_LEVEL_INVALID"
  | "MANIFEST_VERSION_UNSUPPORTED"
  | "MANIFEST_REQUIRED_FIELD_MISSING"
  | "MANIFEST_SOURCE_INVALID"
  | "MANIFEST_SKUS_INVALID"
  | "ASSET_DECLARATION_INVALID"
  | "ASSET_CLIENT_ID_DUPLICATE"
  | "ASSET_CONTENT_IDENTITY_DUPLICATE"
  | "SKU_REFERENCE_INVALID"
  | "FILE_COUNT_OUT_OF_RANGE"
  | "FILE_TOO_LARGE"
  | "TOTAL_SIZE_TOO_LARGE"
  | "FILE_MISSING"
  | "FILE_EXTRA"
  | "FILE_NAME_AMBIGUOUS"
  | "FILE_TYPE_MISMATCH"
  | "FILE_SIZE_MISMATCH"
  | "FILE_DIGEST_MISMATCH";

export interface ImportPreflightErrorLocation {
  readonly section:
    | "sku_attribute"
    | "product_raw_attribute"
    | "video_source";
  readonly index: number;
  readonly field: "name_zh" | "value_zh" | "source_url";
  readonly parentIndex?: number;
}

const ERROR_MESSAGES: Record<ImportPreflightErrorCode, string> = {
  JSON_INVALID: "清单 JSON 无法解析",
  MANIFEST_TOP_LEVEL_INVALID: "清单顶层必须是对象",
  MANIFEST_VERSION_UNSUPPORTED: "清单版本必须为 1.1",
  MANIFEST_REQUIRED_FIELD_MISSING: "清单缺少必需字段",
  MANIFEST_SOURCE_INVALID:
    "当前仅支持符合 1688 清单 v1.1 的数字商品编号和详情页地址",
  MANIFEST_SKUS_INVALID: "清单 SKU 声明无效",
  ASSET_DECLARATION_INVALID: "清单素材声明无效",
  ASSET_CLIENT_ID_DUPLICATE: "清单素材标识重复",
  ASSET_CONTENT_IDENTITY_DUPLICATE: "清单存在重复内容素材",
  SKU_REFERENCE_INVALID: "SKU 引用了未声明的素材",
  FILE_COUNT_OUT_OF_RANGE: "单批素材文件数量必须为 1 到 200",
  FILE_TOO_LARGE: "单个素材文件不得超过 50 MiB",
  TOTAL_SIZE_TOO_LARGE: "单批素材文件总量不得超过 2 GiB",
  FILE_MISSING: "缺少清单声明的素材文件",
  FILE_EXTRA: "选择了清单未声明的素材文件",
  FILE_NAME_AMBIGUOUS: "存在无法唯一匹配的同名素材文件",
  FILE_TYPE_MISMATCH: "素材文件类型与清单不一致",
  FILE_SIZE_MISMATCH: "素材文件大小与清单不一致",
  FILE_DIGEST_MISMATCH: "素材文件摘要与清单不一致",
};

const CLIENT_ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
const FILENAME_PATTERN = /^[^/\\]{1,255}$/;
const SHA256_PATTERN = /^[a-f0-9]{64}$/;
const SUPPLIER_PRODUCT_ID_PATTERN = /^[0-9]{1,32}$/;
const PRODUCT_URL_PATTERN =
  /^https:\/\/detail\.1688\.com\/offer\/[0-9]+\.html(?:[?#][^\s]*)?$/;
const RFC3339_DATE_TIME_PATTERN =
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;
const CONTENT_TYPES = new Set<ImportAssetContentType>([
  "image/jpeg",
  "image/png",
  "image/webp",
]);
const ASSET_KINDS = new Set<ImportAssetKind>([
  "product_image",
  "detail_image",
  "instruction_image",
  "sku_image",
  "package_image",
]);

export class ImportPreflightError extends Error {
  readonly code: ImportPreflightErrorCode;
  readonly clientIds: readonly string[];
  readonly locations: readonly ImportPreflightErrorLocation[];

  constructor(
    code: ImportPreflightErrorCode,
    clientIds: readonly string[] = [],
    locations: readonly ImportPreflightErrorLocation[] = [],
  ) {
    super(ERROR_MESSAGES[code]);
    this.name = "ImportPreflightError";
    this.code = code;
    this.clientIds = Object.freeze([...clientIds]);
    this.locations = Object.freeze(
      locations.map((location) => Object.freeze({ ...location })),
    );
  }
}

function fail(
  code: ImportPreflightErrorCode,
  clientIds: readonly string[] = [],
  locations: readonly ImportPreflightErrorLocation[] = [],
): never {
  throw new ImportPreflightError(code, clientIds, locations);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function hasOwn(value: Record<string, unknown>, key: string): boolean {
  return Object.prototype.hasOwnProperty.call(value, key);
}

function missingAttributeField(
  value: unknown,
): "name_zh" | "value_zh" | undefined {
  if (!isRecord(value) || !hasOwn(value, "name_zh")) {
    return "name_zh";
  }
  if (!hasOwn(value, "value_zh")) {
    return "value_zh";
  }
  return undefined;
}

function parseAsset(value: unknown): ImportManifestAsset {
  if (!isRecord(value)) {
    fail("ASSET_DECLARATION_INVALID");
  }
  const clientId = value.client_id;
  const kind = value.kind;
  const filename = value.filename;
  const sha256 = value.sha256;
  const contentType = value.content_type;
  const byteSize = value.byte_size;
  if (
    typeof clientId !== "string" ||
    !CLIENT_ID_PATTERN.test(clientId) ||
    typeof kind !== "string" ||
    !ASSET_KINDS.has(kind as ImportAssetKind) ||
    typeof filename !== "string" ||
    !FILENAME_PATTERN.test(filename) ||
    typeof sha256 !== "string" ||
    !SHA256_PATTERN.test(sha256) ||
    typeof contentType !== "string" ||
    !CONTENT_TYPES.has(contentType as ImportAssetContentType) ||
    !Number.isSafeInteger(byteSize) ||
    (byteSize as number) < 1 ||
    (byteSize as number) > IMPORT_FILE_LIMITS.maxFileBytes
  ) {
    fail("ASSET_DECLARATION_INVALID");
  }
  return value as unknown as ImportManifestAsset;
}

function parseSku(
  value: unknown,
  declaredClientIds: ReadonlySet<string>,
  skuIndex: number,
): ImportManifestSku {
  if (
    !isRecord(value) ||
    !Array.isArray(value.attributes) ||
    !Array.isArray(value.asset_client_ids) ||
    value.asset_client_ids.some(
      (clientId) =>
        typeof clientId !== "string" || !CLIENT_ID_PATTERN.test(clientId),
    )
  ) {
    fail("MANIFEST_SKUS_INVALID");
  }
  for (const [attributeIndex, attribute] of value.attributes.entries()) {
    const field = missingAttributeField(attribute);
    if (field) {
      fail("MANIFEST_SKUS_INVALID", [], [
        {
          section: "sku_attribute",
          parentIndex: skuIndex,
          index: attributeIndex,
          field,
        },
      ]);
    }
  }
  const clientIds = value.asset_client_ids as string[];
  const unknownClientIds = clientIds.filter(
    (clientId) => !declaredClientIds.has(clientId),
  );
  if (unknownClientIds.length > 0) {
    fail("SKU_REFERENCE_INVALID", unknownClientIds);
  }
  return value as unknown as ImportManifestSku;
}

function validateOptionalNestedRequiredFields(
  value: Record<string, unknown>,
): void {
  const product = value.product as Record<string, unknown>;
  if (hasOwn(product, "raw_attributes")) {
    if (!Array.isArray(product.raw_attributes)) {
      fail("MANIFEST_REQUIRED_FIELD_MISSING");
    }
    for (const [index, attribute] of product.raw_attributes.entries()) {
      const field = missingAttributeField(attribute);
      if (field) {
        fail("MANIFEST_REQUIRED_FIELD_MISSING", [], [
          {
            section: "product_raw_attribute",
            index,
            field,
          },
        ]);
      }
    }
  }

  if (hasOwn(value, "video_sources")) {
    if (!Array.isArray(value.video_sources)) {
      fail("MANIFEST_REQUIRED_FIELD_MISSING");
    }
    for (const [index, videoSource] of value.video_sources.entries()) {
      if (!isRecord(videoSource) || !hasOwn(videoSource, "source_url")) {
        fail("MANIFEST_REQUIRED_FIELD_MISSING", [], [
          {
            section: "video_source",
            index,
            field: "source_url",
          },
        ]);
      }
    }
  }
}

function validateSource(value: Record<string, unknown>): void {
  const source = value.source as Record<string, unknown>;
  const capturedAt = source.captured_at;
  if (
    source.platform !== "1688" ||
    typeof source.product_url !== "string" ||
    source.product_url.length > 2048 ||
    !PRODUCT_URL_PATTERN.test(source.product_url) ||
    typeof source.supplier_product_id !== "string" ||
    !SUPPLIER_PRODUCT_ID_PATTERN.test(source.supplier_product_id) ||
    typeof capturedAt !== "string" ||
    !RFC3339_DATE_TIME_PATTERN.test(capturedAt) ||
    Number.isNaN(Date.parse(capturedAt))
  ) {
    fail("MANIFEST_SOURCE_INVALID");
  }
}

function validateContentIdentities(assets: readonly ImportManifestAsset[]): void {
  const clientsByIdentity = new Map<string, string[]>();
  for (const asset of assets) {
    const identity = `${asset.sha256}:${asset.content_type}`;
    const clientIds = clientsByIdentity.get(identity);
    if (clientIds) {
      clientIds.push(asset.client_id);
    } else {
      clientsByIdentity.set(identity, [asset.client_id]);
    }
  }
  const conflicting = new Set(
    [...clientsByIdentity.values()]
      .filter((clientIds) => clientIds.length > 1)
      .flat(),
  );
  if (conflicting.size > 0) {
    fail(
      "ASSET_CONTENT_IDENTITY_DUPLICATE",
      assets
        .map((asset) => asset.client_id)
        .filter((clientId) => conflicting.has(clientId)),
    );
  }
}

export function parseManifestCandidate(
  candidate: string | unknown,
): ImportManifestCandidate {
  let value = candidate;
  if (typeof candidate === "string") {
    try {
      value = JSON.parse(candidate) as unknown;
    } catch {
      fail("JSON_INVALID");
    }
  }
  if (!isRecord(value)) {
    fail("MANIFEST_TOP_LEVEL_INVALID");
  }
  if (value.schema_version !== "1.1") {
    fail("MANIFEST_VERSION_UNSUPPORTED");
  }
  if (
    !hasOwn(value, "source") ||
    !hasOwn(value, "product") ||
    !hasOwn(value, "skus") ||
    !hasOwn(value, "assets") ||
    !isRecord(value.source) ||
    !isRecord(value.product) ||
    !Array.isArray(value.skus) ||
    !Array.isArray(value.assets)
  ) {
    fail("MANIFEST_REQUIRED_FIELD_MISSING");
  }
  if (
    ["platform", "product_url", "supplier_product_id", "captured_at"].some(
      (field) => !hasOwn(value.source as Record<string, unknown>, field),
    ) ||
    !hasOwn(value.product as Record<string, unknown>, "title_zh")
  ) {
    fail("MANIFEST_REQUIRED_FIELD_MISSING");
  }
  validateSource(value);
  validateOptionalNestedRequiredFields(value);
  if (value.skus.length < 1 || value.skus.length > 500) {
    fail("MANIFEST_SKUS_INVALID");
  }
  if (
    value.assets.length < 1 ||
    value.assets.length > IMPORT_FILE_LIMITS.maxFileCount
  ) {
    fail("FILE_COUNT_OUT_OF_RANGE");
  }

  const assets = value.assets.map(parseAsset);
  const declaredClientIds = new Set(assets.map((asset) => asset.client_id));
  if (declaredClientIds.size !== assets.length) {
    const seen = new Set<string>();
    const duplicateClientIds = assets
      .map((asset) => asset.client_id)
      .filter((clientId) => {
        if (seen.has(clientId)) {
          return true;
        }
        seen.add(clientId);
        return false;
      });
    fail("ASSET_CLIENT_ID_DUPLICATE", duplicateClientIds);
  }
  validateContentIdentities(assets);
  value.skus.forEach((sku, index) =>
    parseSku(sku, declaredClientIds, index),
  );
  return value as unknown as ImportManifestCandidate;
}

function clientsForAssets(assets: readonly ImportManifestAsset[]): string[] {
  return assets.map((asset) => asset.client_id);
}

export async function preflightImportFiles(
  manifest: ImportManifestCandidate,
  files: readonly File[],
  options: ImportFilesPreflightOptions = {},
): Promise<ImportFilesPreflightResult> {
  if (
    files.length < 1 ||
    files.length > IMPORT_FILE_LIMITS.maxFileCount
  ) {
    fail("FILE_COUNT_OUT_OF_RANGE");
  }
  if (files.some((file) => file.size > IMPORT_FILE_LIMITS.maxFileBytes)) {
    fail("FILE_TOO_LARGE");
  }
  const totalBytes = files.reduce((total, file) => total + file.size, 0);
  if (totalBytes > IMPORT_FILE_LIMITS.maxTotalBytes) {
    fail("TOTAL_SIZE_TOO_LARGE");
  }

  const assetsByName = new Map<string, ImportManifestAsset[]>();
  for (const asset of manifest.assets) {
    const existing = assetsByName.get(asset.filename);
    if (existing) {
      existing.push(asset);
    } else {
      assetsByName.set(asset.filename, [asset]);
    }
  }
  const filesByName = new Map<string, File[]>();
  for (const file of files) {
    const existing = filesByName.get(file.name);
    if (existing) {
      existing.push(file);
    } else {
      filesByName.set(file.name, [file]);
    }
  }

  const missingAssets = manifest.assets.filter(
    (asset) => !filesByName.has(asset.filename),
  );
  if (missingAssets.length > 0) {
    fail("FILE_MISSING", clientsForAssets(missingAssets));
  }
  if ([...filesByName.keys()].some((name) => !assetsByName.has(name))) {
    fail("FILE_EXTRA");
  }
  for (const [name, declaredAssets] of assetsByName) {
    const selectedFiles = filesByName.get(name) ?? [];
    if (selectedFiles.length > declaredAssets.length) {
      fail("FILE_NAME_AMBIGUOUS", clientsForAssets(declaredAssets));
    }
    if (selectedFiles.length < declaredAssets.length) {
      fail("FILE_MISSING", clientsForAssets(declaredAssets));
    }
  }
  for (const asset of manifest.assets) {
    const sameName = filesByName.get(asset.filename) ?? [];
    const sameType = sameName.filter(
      (file) => file.type === asset.content_type,
    );
    if (sameType.length === 0) {
      fail("FILE_TYPE_MISMATCH", [asset.client_id]);
    }
    if (!sameType.some((file) => file.size === asset.byte_size)) {
      fail("FILE_SIZE_MISMATCH", [asset.client_id]);
    }
  }

  const hashes = await hashFilesWithLimit(
    files,
    options.concurrency ?? 2,
    options.signal,
  );
  const indexedFiles = files.map((file, index) => ({
    file,
    hash: hashes[index],
  }));
  const usedFiles = new Set<File>();
  const items = manifest.assets.map((asset) => {
    const sameName = indexedFiles.filter(
      ({ file }) => file.name === asset.filename,
    );
    const sameType = sameName.filter(
      ({ file }) => file.type === asset.content_type,
    );
    if (sameType.length === 0) {
      fail("FILE_TYPE_MISMATCH", [asset.client_id]);
    }
    const sameSize = sameType.filter(
      ({ file }) => file.size === asset.byte_size,
    );
    if (sameSize.length === 0) {
      fail("FILE_SIZE_MISMATCH", [asset.client_id]);
    }
    const exact = sameSize.filter(({ hash }) => hash === asset.sha256);
    if (exact.length === 0) {
      fail("FILE_DIGEST_MISMATCH", [asset.client_id]);
    }
    if (exact.length > 1 || usedFiles.has(exact[0].file)) {
      fail("FILE_NAME_AMBIGUOUS", [asset.client_id]);
    }
    usedFiles.add(exact[0].file);
    return {
      clientId: asset.client_id,
      file: exact[0].file,
      sha256: exact[0].hash,
    };
  });
  if (usedFiles.size !== files.length) {
    fail("FILE_EXTRA");
  }
  return { items, totalBytes };
}
