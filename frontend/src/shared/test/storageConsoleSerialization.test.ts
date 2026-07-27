import { describe, expect, it } from "vitest";

import { installConsoleSerializerInBrowser } from "../../../e2e/fixtures/storageUploadFixture";

describe("storage E2E console serialization", () => {
  it("recursively exposes signed fields and object keys in object arguments", () => {
    installConsoleSerializerInBrowser();
    const serialize = (
      window as typeof window & {
        __storageE2eSerializeConsoleValue?: (value: unknown) => string;
      }
    ).__storageE2eSerializeConsoleValue;
    const objectKey = "tenant/asset/private-object.png";

    const serialized = serialize?.({
      request: {
        url: `http://storage.test/file?X-Amz-Signature=secret`,
        objectKey,
      },
    });

    expect(serialized).toContain("X-Amz-Signature");
    expect(serialized).toContain(objectKey);
  });

  it("handles circular and throwing values without hiding safe sibling fields", () => {
    installConsoleSerializerInBrowser();
    const serialize = (
      window as typeof window & {
        __storageE2eSerializeConsoleValue?: (value: unknown) => string;
      }
    ).__storageE2eSerializeConsoleValue!;
    const circular: Record<string, unknown> = { marker: "X-Amz-Credential" };
    circular.self = circular;
    Object.defineProperty(circular, "throwing", {
      enumerable: true,
      get: () => {
        throw new Error("unserializable-value");
      },
    });

    expect(() => serialize(circular)).not.toThrow();
    expect(serialize(circular)).toContain("X-Amz-Credential");
    expect(serialize(circular)).toContain("unserializable-value");
  });
});
