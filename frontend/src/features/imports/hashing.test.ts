import { describe, expect, it } from "vitest";

import { hashFilesWithLimit, sha256File } from "./hashing";

const HELLO_SHA256 =
  "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824";
const ABC_SHA256 =
  "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";

class ReadProbeFile extends File {
  static activeReads = 0;
  static maxActiveReads = 0;
  static startedReads = 0;

  readonly #content: string;
  readonly #delayMs: number;

  constructor(content: string, name: string, delayMs = 10) {
    super([content], name, { type: "image/png" });
    this.#content = content;
    this.#delayMs = delayMs;
  }

  static reset() {
    ReadProbeFile.activeReads = 0;
    ReadProbeFile.maxActiveReads = 0;
    ReadProbeFile.startedReads = 0;
  }

  override async arrayBuffer() {
    ReadProbeFile.startedReads += 1;
    ReadProbeFile.activeReads += 1;
    ReadProbeFile.maxActiveReads = Math.max(
      ReadProbeFile.maxActiveReads,
      ReadProbeFile.activeReads,
    );
    try {
      await new Promise((resolve) => setTimeout(resolve, this.#delayMs));
      return new TextEncoder().encode(this.#content).buffer;
    } finally {
      ReadProbeFile.activeReads -= 1;
    }
  }
}

describe("sha256File", () => {
  it("hashes the bytes read from a real File with browser Web Crypto", async () => {
    const file = new File(["hello"], "main.png", { type: "image/png" });

    await expect(sha256File(file)).resolves.toBe(HELLO_SHA256);
  });

  it("hashes a real Blob without depending on file metadata", async () => {
    const blob = new Blob(["abc"], { type: "application/octet-stream" });

    await expect(sha256File(blob)).resolves.toBe(ABC_SHA256);
  });

  it("rejects an already-aborted read with a stable AbortError", async () => {
    const controller = new AbortController();
    controller.abort(new Error("private abort reason"));

    const error = await sha256File(new Blob(["hello"]), controller.signal).catch(
      (reason: unknown) => reason,
    );

    expect(error).toBeInstanceOf(DOMException);
    expect(error).toMatchObject({ name: "AbortError" });
    expect(String(error)).not.toContain("private abort reason");
  });

  it("cancels an in-flight real FileReader without exposing the abort reason", async () => {
    const controller = new AbortController();
    const file = new File([new Uint8Array(1024 * 1024)], "large.png", {
      type: "image/png",
    });

    const hashing = sha256File(file, controller.signal);
    controller.abort(new Error("private in-flight reason"));
    const error = await hashing.catch((reason: unknown) => reason);

    expect(error).toBeInstanceOf(DOMException);
    expect(error).toMatchObject({ name: "AbortError" });
    expect(String(error)).not.toContain("private in-flight reason");
  });
});

describe("hashFilesWithLimit", () => {
  it("preserves input order while never starting more than the requested small concurrency", async () => {
    ReadProbeFile.reset();
    const files = [
      new ReadProbeFile("hello", "one.png"),
      new ReadProbeFile("abc", "two.png"),
      new ReadProbeFile("hello", "three.png"),
      new ReadProbeFile("abc", "four.png"),
      new ReadProbeFile("hello", "five.png"),
    ];

    const hashes = await hashFilesWithLimit(files, 2);

    expect(hashes).toEqual([
      HELLO_SHA256,
      ABC_SHA256,
      HELLO_SHA256,
      ABC_SHA256,
      HELLO_SHA256,
    ]);
    expect(ReadProbeFile.maxActiveReads).toBeLessThanOrEqual(2);
    expect(ReadProbeFile.startedReads).toBe(files.length);
  });

  it("does not eagerly call arrayBuffer for every file", async () => {
    ReadProbeFile.reset();
    const files = Array.from(
      { length: 8 },
      (_, index) => new ReadProbeFile("hello", `${index}.png`, 40),
    );

    const hashing = hashFilesWithLimit(files, 2);
    await new Promise((resolve) => setTimeout(resolve, 5));

    expect(ReadProbeFile.startedReads).toBe(2);

    await hashing;
  });

  it("aborts in-flight work and does not schedule the remaining files", async () => {
    ReadProbeFile.reset();
    const files = Array.from(
      { length: 8 },
      (_, index) => new ReadProbeFile("hello", `${index}.png`, 100),
    );
    const controller = new AbortController();

    const hashing = hashFilesWithLimit(files, 2, controller.signal);
    await new Promise((resolve) => setTimeout(resolve, 5));
    controller.abort();
    const error = await hashing.catch((reason: unknown) => reason);

    expect(error).toBeInstanceOf(DOMException);
    expect(error).toMatchObject({ name: "AbortError" });
    expect(ReadProbeFile.startedReads).toBe(2);
    await new Promise((resolve) => setTimeout(resolve, 120));
    expect(ReadProbeFile.activeReads).toBe(0);
    expect(ReadProbeFile.startedReads).toBe(2);
  });

  it.each([0, -1, 1.5, 5])(
    "rejects an unsafe concurrency before reading files: %s",
    async (concurrency) => {
      ReadProbeFile.reset();

      await expect(
        hashFilesWithLimit([new ReadProbeFile("hello", "one.png")], concurrency),
      ).rejects.toThrow("摘要并发数必须是 1 到 4 的整数");
      expect(ReadProbeFile.startedReads).toBe(0);
    },
  );
});
