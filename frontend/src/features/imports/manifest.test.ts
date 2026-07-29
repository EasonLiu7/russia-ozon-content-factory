import { describe, expect, it } from "vitest";

import { createOperationIdempotencyKey } from "@/shared/lib/idempotency";

import {
  ImportPreflightError,
  parseManifestCandidate,
  preflightImportFiles,
} from "./manifest";
import type { ImportManifestCandidate } from "./types";

const HELLO_SHA256 =
  "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824";
const ABC_SHA256 =
  "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";

function makeManifest(
  overrides: Partial<ImportManifestCandidate> = {},
): ImportManifestCandidate {
  return {
    schema_version: "1.1",
    source: {
      platform: "1688",
      product_url: "https://detail.1688.com/offer/123.html",
      supplier_product_id: "123",
      captured_at: "2026-07-27T00:00:00Z",
    },
    product: { title_zh: "测试商品" },
    skus: [
      {
        attributes: [{ name_zh: "颜色", value_zh: "红色" }],
        asset_client_ids: ["asset-main"],
      },
    ],
    assets: [
      {
        client_id: "asset-main",
        kind: "product_image" as const,
        filename: "main.png",
        sha256: HELLO_SHA256,
        content_type: "image/png" as const,
        byte_size: 5,
      },
    ],
    ...overrides,
  };
}

function expectPreflightError(
  action: () => unknown,
  code: ImportPreflightError["code"],
): ImportPreflightError {
  try {
    action();
  } catch (error) {
    expect(error).toBeInstanceOf(ImportPreflightError);
    expect(error).toMatchObject({ code });
    return error as ImportPreflightError;
  }
  throw new Error(`expected ${code}`);
}

async function expectAsyncPreflightError(
  action: () => Promise<unknown>,
  code: ImportPreflightError["code"],
): Promise<ImportPreflightError> {
  try {
    await action();
  } catch (error) {
    expect(error).toBeInstanceOf(ImportPreflightError);
    expect(error).toMatchObject({ code });
    return error as ImportPreflightError;
  }
  throw new Error(`expected ${code}`);
}

class SizedFile extends File {
  readonly #declaredSize: number;

  constructor(name: string, type: string, declaredSize: number) {
    super(["x"], name, { type });
    this.#declaredSize = declaredSize;
  }

  override get size() {
    return this.#declaredSize;
  }
}

class ReadCountingFile extends File {
  readCount = 0;
  readonly #content: string;

  constructor(content: string, name: string, type: string) {
    super([content], name, { type });
    this.#content = content;
  }

  override async arrayBuffer() {
    this.readCount += 1;
    return new TextEncoder().encode(this.#content).buffer;
  }
}

describe("parseManifestCandidate", () => {
  it("parses a valid 1.1 top-level manifest without rewriting the candidate", () => {
    const candidate = makeManifest();

    const parsed = parseManifestCandidate(JSON.stringify(candidate));

    expect(parsed).toEqual(candidate);
  });

  it("returns the original manifest object without copying or rewriting valid optional collections", () => {
    const candidate = makeManifest({
      product: {
        title_zh: "测试商品",
        raw_attributes: [{ name_zh: "材质", value_zh: "木材" }],
      },
      video_sources: [{ source_url: "https://video.example/demo.mp4" }],
    });

    const parsed = parseManifestCandidate(candidate);

    expect(parsed).toBe(candidate);
    expect(parsed.product.raw_attributes).toBe(
      candidate.product.raw_attributes,
    );
    expect(parsed.video_sources).toBe(candidate.video_sources);
  });

  it("rejects malformed JSON without echoing the source text", () => {
    const secretLikeSource = '{"schema_version":"1.1","token":"do-not-echo"';

    const error = expectPreflightError(
      () => parseManifestCandidate(secretLikeSource),
      "JSON_INVALID",
    );

    expect(error.message).not.toContain("do-not-echo");
  });

  it.each([null, [], JSON.stringify("manifest"), 1])(
    "rejects a non-object top level: %j",
    (candidate) => {
      expectPreflightError(
        () => parseManifestCandidate(candidate),
        "MANIFEST_TOP_LEVEL_INVALID",
      );
    },
  );

  it("rejects a schema version other than the exact string 1.1", () => {
    const candidate = makeManifest({ schema_version: "1.0" as "1.1" });

    expectPreflightError(
      () => parseManifestCandidate(candidate),
      "MANIFEST_VERSION_UNSUPPORTED",
    );
  });

  it.each([
    {
      platform: "other",
      product_url: "https://detail.1688.com/offer/123.html",
      supplier_product_id: "123",
      captured_at: "2026-07-27T00:00:00Z",
    },
    {
      platform: "1688",
      product_url: "https://detail.1688.com/offer/test-product.html",
      supplier_product_id: "123",
      captured_at: "2026-07-27T00:00:00Z",
    },
    {
      platform: "1688",
      product_url: "https://detail.1688.com/offer/123.html",
      supplier_product_id: "supplier-123",
      captured_at: "2026-07-27T00:00:00Z",
    },
    {
      platform: "1688",
      product_url: "https://detail.1688.com/offer/123.html",
      supplier_product_id: "123",
      captured_at: "not-a-date",
    },
  ])("rejects a source outside the current 1688 v1.1 contract: %j", (source) => {
    expectPreflightError(
      () => parseManifestCandidate(makeManifest({ source })),
      "MANIFEST_SOURCE_INVALID",
    );
  });

  it("accepts the controlled 1688 URL query/fragment and RFC3339 offset forms", () => {
    const candidate = makeManifest({
      source: {
        platform: "1688",
        product_url:
          "https://detail.1688.com/offer/16880001.html?from=test#detail",
        supplier_product_id: "16880001",
        captured_at: "2026-07-27T08:00:00.123+08:00",
      },
    });

    expect(parseManifestCandidate(candidate)).toBe(candidate);
  });

  it.each(["source", "product", "skus", "assets"] as const)(
    "rejects a missing top-level required field: %s",
    (field) => {
      const candidate = makeManifest() as unknown as Record<string, unknown>;
      delete candidate[field];

      expectPreflightError(
        () => parseManifestCandidate(candidate),
        "MANIFEST_REQUIRED_FIELD_MISSING",
      );
    },
  );

  it.each([
    ["source", "platform"],
    ["source", "product_url"],
    ["source", "supplier_product_id"],
    ["source", "captured_at"],
    ["product", "title_zh"],
  ] as const)("rejects a missing %s.%s required field", (section, field) => {
    const candidate = makeManifest();
    const nested = {
      ...(candidate[section] as Readonly<Record<string, unknown>>),
    };
    delete nested[field];

    expectPreflightError(
      () =>
        parseManifestCandidate({
          ...candidate,
          [section]: nested,
        }),
      "MANIFEST_REQUIRED_FIELD_MISSING",
    );
  });

  it.each(["attributes", "asset_client_ids"] as const)(
    "rejects a missing SKU required field: %s",
    (field) => {
      const candidate = makeManifest();
      const sku = { ...candidate.skus[0] } as Record<string, unknown>;
      delete sku[field];

      expectPreflightError(
        () => parseManifestCandidate({ ...candidate, skus: [sku] }),
        "MANIFEST_SKUS_INVALID",
      );
    },
  );

  it.each(["name_zh", "value_zh"] as const)(
    "rejects a SKU attribute missing %s with only a safe location",
    (field) => {
      const candidate = makeManifest();
      const attribute = {
        ...(candidate.skus[0].attributes[0] as Record<string, unknown>),
      };
      delete attribute[field];

      const error = expectPreflightError(
        () =>
          parseManifestCandidate({
            ...candidate,
            skus: [
              {
                ...candidate.skus[0],
                attributes: [attribute],
              },
            ],
          }),
        "MANIFEST_SKUS_INVALID",
      );

      expect(error.locations).toEqual([
        {
          section: "sku_attribute",
          parentIndex: 0,
          index: 0,
          field,
        },
      ]);
      expect(error.message).not.toContain("颜色");
      expect(error.message).not.toContain("红色");
    },
  );

  it.each(["name_zh", "value_zh"] as const)(
    "rejects a product raw attribute missing %s while keeping the whole collection optional",
    (field) => {
      const attribute: Record<string, unknown> = {
        name_zh: "材质",
        value_zh: "木材",
      };
      delete attribute[field];
      const candidate = makeManifest({
        product: {
          title_zh: "测试商品",
          raw_attributes: [attribute],
        },
      });

      const error = expectPreflightError(
        () => parseManifestCandidate(candidate),
        "MANIFEST_REQUIRED_FIELD_MISSING",
      );

      expect(error.locations).toEqual([
        {
          section: "product_raw_attribute",
          index: 0,
          field,
        },
      ]);
      expect(error.message).not.toContain("材质");
      expect(error.message).not.toContain("木材");
      expect(() =>
        parseManifestCandidate(
          makeManifest({ product: { title_zh: "测试商品" } }),
        ),
      ).not.toThrow();
    },
  );

  it("rejects a video source missing source_url while keeping the whole collection optional", () => {
    const candidate = makeManifest({
      video_sources: [{ private_url: "https://secret.example/video.mp4" }],
    });

    const error = expectPreflightError(
      () => parseManifestCandidate(candidate),
      "MANIFEST_REQUIRED_FIELD_MISSING",
    );

    expect(error.locations).toEqual([
      {
        section: "video_source",
        index: 0,
        field: "source_url",
      },
    ]);
    expect(error.message).not.toContain("secret.example");
    expect(() => parseManifestCandidate(makeManifest())).not.toThrow();
  });

  it.each([0, 201])(
    "enforces the current single-batch asset count limit: %s",
    (count) => {
      const assets = Array.from({ length: count }, (_, index) => ({
        client_id: `asset-${index}`,
        kind: "product_image" as const,
        filename: `asset-${index}.png`,
        sha256: index.toString(16).padStart(64, "0"),
        content_type: "image/png" as const,
        byte_size: 1,
      }));

      expectPreflightError(
        () => parseManifestCandidate(makeManifest({ assets })),
        "FILE_COUNT_OUT_OF_RANGE",
      );
    },
  );

  it.each([0, 501])("rejects an invalid SKU count: %s", (count) => {
    const skus = Array.from({ length: count }, () => ({
      attributes: [],
      asset_client_ids: ["asset-main"],
    }));

    expectPreflightError(
      () => parseManifestCandidate(makeManifest({ skus })),
      "MANIFEST_SKUS_INVALID",
    );
  });

  it.each([
    ["client_id"],
    ["kind"],
    ["filename"],
    ["sha256"],
    ["content_type"],
    ["byte_size"],
  ] as const)("rejects a missing asset field: %s", (field) => {
    const asset = { ...makeManifest().assets[0] } as Record<string, unknown>;
    delete asset[field];

    expectPreflightError(
      () => parseManifestCandidate(makeManifest({ assets: [asset as never] })),
      "ASSET_DECLARATION_INVALID",
    );
  });

  it("reports every client id participating in duplicate content identities", () => {
    const duplicateSha = "a".repeat(64);
    const candidate = makeManifest({
      assets: [
        {
          client_id: "asset-alpha",
          kind: "product_image",
          filename: "alpha.png",
          sha256: duplicateSha,
          content_type: "image/png",
          byte_size: 5,
        },
        {
          client_id: "asset-beta",
          kind: "detail_image",
          filename: "beta.png",
          sha256: duplicateSha,
          content_type: "image/png",
          byte_size: 3,
        },
        {
          client_id: "asset-gamma",
          kind: "sku_image",
          filename: "gamma.png",
          sha256: duplicateSha,
          content_type: "image/png",
          byte_size: 7,
        },
      ],
    });

    const error = expectPreflightError(
      () => parseManifestCandidate(candidate),
      "ASSET_CONTENT_IDENTITY_DUPLICATE",
    );

    expect(error.clientIds).toEqual([
      "asset-alpha",
      "asset-beta",
      "asset-gamma",
    ]);
    expect(error.message).not.toContain(duplicateSha);
  });

  it("allows multiple SKUs to reference the same declared client id", () => {
    const candidate = makeManifest({
      skus: [
        { attributes: [], asset_client_ids: ["asset-main"] },
        { attributes: [], asset_client_ids: ["asset-main"] },
      ],
    });

    expect(parseManifestCandidate(candidate)).toEqual(candidate);
  });

  it("keeps equal digests with different content types as distinct identities", () => {
    const candidate = makeManifest({
      assets: [
        {
          client_id: "asset-jpeg",
          kind: "product_image",
          filename: "main.jpg",
          sha256: HELLO_SHA256,
          content_type: "image/jpeg",
          byte_size: 5,
        },
        {
          client_id: "asset-png",
          kind: "detail_image",
          filename: "main.png",
          sha256: HELLO_SHA256,
          content_type: "image/png",
          byte_size: 5,
        },
      ],
      skus: [
        {
          attributes: [],
          asset_client_ids: ["asset-jpeg", "asset-png"],
        },
      ],
    });

    expect(parseManifestCandidate(candidate)).toEqual(candidate);
  });
});

describe("preflightImportFiles", () => {
  it("matches real File objects by name, type, size, and SHA-256", async () => {
    const manifest = parseManifestCandidate(
      makeManifest({
        assets: [
          {
            client_id: "asset-main",
            kind: "product_image",
            filename: "main.png",
            sha256: HELLO_SHA256,
            content_type: "image/png",
            byte_size: 5,
          },
          {
            client_id: "asset-detail",
            kind: "detail_image",
            filename: "detail.jpg",
            sha256: ABC_SHA256,
            content_type: "image/jpeg",
            byte_size: 3,
          },
        ],
      }),
    );
    const main = new File(["hello"], "main.png", { type: "image/png" });
    const detail = new File(["abc"], "detail.jpg", { type: "image/jpeg" });

    const result = await preflightImportFiles(manifest, [detail, main]);

    expect(result.totalBytes).toBe(8);
    expect(result.items).toEqual([
      expect.objectContaining({ clientId: "asset-main", file: main }),
      expect.objectContaining({ clientId: "asset-detail", file: detail }),
    ]);
  });

  it("rejects missing and extra files without exposing local filenames", async () => {
    const manifest = parseManifestCandidate(makeManifest());
    const extra = new File(["hello"], "private-local-name.png", {
      type: "image/png",
    });

    const error = await expectAsyncPreflightError(
      () => preflightImportFiles(manifest, [extra]),
      "FILE_MISSING",
    );

    expect(error.clientIds).toEqual(["asset-main"]);
    expect(error.message).not.toContain("private-local-name.png");
    await expectAsyncPreflightError(
      () =>
        preflightImportFiles(
          manifest,
          [
            new File(["hello"], "main.png", { type: "image/png" }),
            extra,
          ],
        ),
      "FILE_EXTRA",
    );
  });

  it.each([
    [
      "FILE_TYPE_MISMATCH",
      new File(["hello"], "main.png", { type: "image/jpeg" }),
    ],
    [
      "FILE_SIZE_MISMATCH",
      new File(["hello!"], "main.png", { type: "image/png" }),
    ],
    [
      "FILE_DIGEST_MISMATCH",
      new File(["world"], "main.png", { type: "image/png" }),
    ],
  ] as const)("rejects %s using only the affected client id", async (code, file) => {
    const manifest = parseManifestCandidate(makeManifest());

    const error = await expectAsyncPreflightError(
      () => preflightImportFiles(manifest, [file]),
      code,
    );

    expect(error.clientIds).toEqual(["asset-main"]);
    expect(error.message).not.toMatch(/[a-f0-9]{64}/);
    expect(error.message).not.toMatch(/[A-Za-z]:[\\/]/);
  });

  it.each([
    [
      "FILE_TYPE_MISMATCH",
      new ReadCountingFile("hello", "main.png", "image/jpeg"),
    ],
    [
      "FILE_SIZE_MISMATCH",
      new ReadCountingFile("hello!", "main.png", "image/png"),
    ],
  ] as const)(
    "rejects %s before allocating any file buffer",
    async (code, file) => {
      const manifest = parseManifestCandidate(makeManifest());

      await expectAsyncPreflightError(
        () => preflightImportFiles(manifest, [file]),
        code,
      );

      expect(file.readCount).toBe(0);
    },
  );

  it("rejects same-name ambiguity instead of selecting one identical local file", async () => {
    const manifest = parseManifestCandidate(makeManifest());
    const first = new File(["hello"], "main.png", { type: "image/png" });
    const second = new File(["hello"], "main.png", { type: "image/png" });

    const error = await expectAsyncPreflightError(
      () => preflightImportFiles(manifest, [first, second]),
      "FILE_NAME_AMBIGUOUS",
    );

    expect(error.clientIds).toEqual(["asset-main"]);
  });

  it("disambiguates same-name files only when type, size, and digest select one each", async () => {
    const manifest = parseManifestCandidate(
      makeManifest({
        assets: [
          {
            client_id: "asset-png",
            kind: "product_image",
            filename: "same-name",
            sha256: HELLO_SHA256,
            content_type: "image/png",
            byte_size: 5,
          },
          {
            client_id: "asset-jpeg",
            kind: "detail_image",
            filename: "same-name",
            sha256: ABC_SHA256,
            content_type: "image/jpeg",
            byte_size: 3,
          },
        ],
        skus: [
          {
            attributes: [],
            asset_client_ids: ["asset-png", "asset-jpeg"],
          },
        ],
      }),
    );
    const png = new File(["hello"], "same-name", { type: "image/png" });
    const jpeg = new File(["abc"], "same-name", { type: "image/jpeg" });

    const result = await preflightImportFiles(manifest, [jpeg, png]);

    expect(result.items.map(({ clientId, file }) => [clientId, file])).toEqual([
      ["asset-png", png],
      ["asset-jpeg", jpeg],
    ]);
  });

  it.each([0, 201])(
    "enforces the selected file count limit before hashing: %s",
    async (count) => {
      const manifest = parseManifestCandidate(makeManifest());
      const files = Array.from(
        { length: count },
        (_, index) =>
          new File(["hello"], `asset-${index}.png`, { type: "image/png" }),
      );

      await expectAsyncPreflightError(
        () => preflightImportFiles(manifest, files),
        "FILE_COUNT_OUT_OF_RANGE",
      );
    },
  );

  it("rejects a single selected file larger than 50 MiB before reading it", async () => {
    const manifest = parseManifestCandidate(makeManifest());
    const oversized = new SizedFile("main.png", "image/png", 50 * 1024 * 1024 + 1);

    await expectAsyncPreflightError(
      () => preflightImportFiles(manifest, [oversized]),
      "FILE_TOO_LARGE",
    );
  });

  it("rejects a selected total larger than 2 GiB before reading files", async () => {
    const assetCount = 42;
    const assets = Array.from({ length: assetCount }, (_, index) => ({
      client_id: `asset-${index}`,
      kind: "product_image" as const,
      filename: `asset-${index}.png`,
      sha256: index.toString(16).padStart(64, "0"),
      content_type: "image/png" as const,
      byte_size: 50 * 1024 * 1024,
    }));
    const manifest = parseManifestCandidate(
      makeManifest({
        assets,
        skus: [{ attributes: [], asset_client_ids: ["asset-0"] }],
      }),
    );
    const files = assets.map(
      (asset) =>
        new SizedFile(asset.filename, asset.content_type, asset.byte_size),
    );

    await expectAsyncPreflightError(
      () => preflightImportFiles(manifest, files),
      "TOTAL_SIZE_TOO_LARGE",
    );
  });
});

describe("createOperationIdempotencyKey", () => {
  it("creates a fresh non-sensitive key accepted by the API header contract", () => {
    const first = createOperationIdempotencyKey();
    const second = createOperationIdempotencyKey();

    expect(first).toMatch(/^[A-Za-z0-9._:-]{1,128}$/);
    expect(second).toMatch(/^[A-Za-z0-9._:-]{1,128}$/);
    expect(second).not.toBe(first);
  });
});
