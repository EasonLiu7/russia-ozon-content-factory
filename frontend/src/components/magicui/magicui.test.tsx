import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AnimatedGridPattern } from "./animated-grid-pattern";
import { BlurFade } from "./blur-fade";
import { MagicCard } from "./magic-card";
import { ShineBorder } from "./shine-border";

const UPSTREAM_COMMIT = "8e5e9eb7c2a7e7ac1440f413b847d7ddb9c67e0a";
const UPSTREAM_PATHS = [
  "apps/www/registry/magicui/animated-grid-pattern.tsx",
  "apps/www/registry/magicui/blur-fade.tsx",
  "apps/www/registry/magicui/magic-card.tsx",
  "apps/www/registry/magicui/shine-border.tsx",
] as const;

const originalMatchMedia = window.matchMedia;

afterEach(() => {
  window.matchMedia = originalMatchMedia;
  vi.restoreAllMocks();
});

function useReducedMotionPreference() {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query === "(prefers-reduced-motion: reduce)",
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }));
}

describe("Magic UI adaptations", () => {
  it("keeps interactive semantics and focus intact when motion is reduced", () => {
    useReducedMotionPreference();

    render(
      <BlurFade>
        <MagicCard>
          <ShineBorder>
            <button type="button">新建导入</button>
          </ShineBorder>
        </MagicCard>
      </BlurFade>,
    );

    const action = screen.getByRole("button", { name: "新建导入" });
    action.focus();
    fireEvent.mouseMove(action, { clientX: 20, clientY: 20 });

    expect(action).toHaveFocus();
    expect(screen.getByTestId("blur-fade")).toHaveAttribute(
      "data-motion",
      "disabled",
    );
    expect(screen.getByTestId("magic-card")).toHaveAttribute(
      "data-motion",
      "disabled",
    );
    expect(screen.getByTestId("shine-border")).toHaveAttribute(
      "data-motion",
      "disabled",
    );
  });

  it("marks the decorative grid hidden from assistive technology", () => {
    useReducedMotionPreference();
    const { container } = render(<AnimatedGridPattern />);

    const grid = container.querySelector("svg");
    expect(grid).toHaveAttribute("aria-hidden", "true");
    expect(grid).toHaveAttribute("focusable", "false");
    expect(grid).toHaveAttribute("data-motion", "disabled");
  });

  it("keeps the adapted component set and MIT notice aligned to the exact upstream commit", () => {
    const currentDirectory = join(
      process.cwd(),
      "src",
      "components",
      "magicui",
    );
    const noticePath = join(process.cwd(), "THIRD_PARTY_NOTICES.md");
    const sourceFiles = readdirSync(currentDirectory)
      .filter(
        (name) => name.endsWith(".tsx") && !name.endsWith(".test.tsx"),
      )
      .sort();
    const notice = readFileSync(noticePath, "utf8");
    const noticeLines = notice.split(/\r?\n/);

    expect(sourceFiles).toEqual([
      "animated-grid-pattern.tsx",
      "blur-fade.tsx",
      "magic-card.tsx",
      "shine-border.tsx",
    ]);
    expect(notice).toContain("https://github.com/magicuidesign/magicui");
    expect(notice).toContain(UPSTREAM_COMMIT);
    expect(notice).toContain("MIT");
    expect(noticeLines).toContain("Copyright (c) Magic UI");
    expect(notice).not.toContain("Copyright (c) Magic UI contributors");
    for (const upstreamPath of UPSTREAM_PATHS) {
      expect(notice).toContain(upstreamPath);
      const source = readFileSync(
        join(currentDirectory, upstreamPath.split("/").at(-1) ?? ""),
        "utf8",
      );
      expect(source).toContain("SPDX-License-Identifier: MIT");
      expect(source).toContain(UPSTREAM_COMMIT);
      expect(source).toContain(upstreamPath);
    }
  });
});
