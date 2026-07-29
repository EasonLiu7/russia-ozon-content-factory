import { describe, expect, it } from "vitest";

import { parseBuildInfo } from "./buildInfo";

describe("parseBuildInfo", () => {
  it("accepts an immutable build identity for an approved channel", () => {
    expect(
      parseBuildInfo({
        channel: "beta",
        gitSha: "1234567890abcdef",
        version: "0.2.0",
      }),
    ).toEqual({
      channel: "beta",
      gitSha: "1234567890abcdef",
      version: "0.2.0",
    });
  });

  it.each(["development", "public", "customer"])(
    "rejects unsupported channel %s",
    (channel) => {
      expect(() =>
        parseBuildInfo({
          channel,
          gitSha: "1234567890abcdef",
          version: "0.2.0",
        }),
      ).toThrow("VITE_APP_CHANNEL");
    },
  );

  it.each([
    { gitSha: "short", version: "0.2.0" },
    { gitSha: "1234567890abcdef", version: "" },
  ])("rejects an incomplete build identity", (input) => {
    expect(() =>
      parseBuildInfo({ ...input, channel: "preview" }),
    ).toThrow();
  });
});
