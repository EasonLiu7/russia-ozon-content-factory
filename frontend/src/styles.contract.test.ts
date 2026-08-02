import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const styles = readFileSync(
  path.resolve(process.cwd(), "src/styles.css"),
  "utf8",
).replaceAll("\r\n", "\n");
const publicCompose = readFileSync(
  path.resolve(process.cwd(), "../compose.public.yaml"),
  "utf8",
).replaceAll("\r\n", "\n");

function cssRule(selector: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return styles.match(new RegExp(`${escaped}\\s*\\{([^}]+)\\}`))?.[1] ?? "";
}

describe("responsive shell style contract", () => {
  it("lets the public frame use wide desktop viewports", () => {
    const publicFrame = cssRule(
      ".gx-public-header,\n  .gx-public-hero,\n  .gx-public-capabilities,\n  .gx-public-footer",
    );

    expect(publicFrame).toContain("max-width: 2200px");
    expect(publicFrame).toContain("clamp(");
    expect(publicFrame).not.toContain("max-width: 1240px");
  });

  it("keeps the desktop sidebar below the sticky header while content scrolls", () => {
    const sidebar = cssRule(".gx-sidebar");
    const navigation = cssRule(".gx-navigation");

    expect(sidebar).toContain("position: sticky");
    expect(sidebar).toContain("top: 68px");
    expect(sidebar).toContain("height: calc(100dvh - 68px)");
    expect(navigation).toContain("max-height: calc(100dvh - 114px)");
  });

  it("keeps every OPS requirement navigation entry reachable on narrow screens", () => {
    const opsNav = cssRule(".gx-ops-header nav");
    const opsNavLink = cssRule(".gx-ops-header nav a");

    expect(opsNav).toContain("min-width: 0");
    expect(opsNav).toContain("overflow-x: auto");
    expect(opsNavLink).toContain("flex: 0 0 auto");
    expect(opsNavLink).toContain("white-space: nowrap");
  });

  it("contains wide OPS requirement matrices without widening the page", () => {
    const requirements = cssRule(".gx-ops-requirements");
    const content = cssRule(".gx-ops-requirements__content");
    const section = cssRule(".gx-ops-requirements__section");
    const matrixWrap = cssRule(".gx-ops-requirements__matrix-wrap");

    expect(requirements).toContain("min-width: 0");
    expect(requirements).toContain("max-width: 100%");
    expect(content).toContain("min-width: 0");
    expect(content).toContain("grid-template-columns: minmax(0, 1fr)");
    expect(section).toContain("min-width: 0");
    expect(matrixWrap).toContain("min-width: 0");
    expect(matrixWrap).toContain("max-width: 100%");
    expect(matrixWrap).toContain("width: 100%");
    expect(matrixWrap).toContain("overflow-x: auto");
  });
});

describe("public frontend build contract", () => {
  it.each(["beta", "preview", "app", "ops"])(
    "passes the workspace origin into the %s frontend image",
    (channel) => {
      const serviceBlock =
        publicCompose.match(
          new RegExp(
            `  frontend-${channel}:\\n([\\s\\S]*?)(?=\\n  [a-z][a-z0-9-]*:|$)`,
          ),
        )?.[1] ?? "";

      expect(serviceBlock).toContain(
        "VITE_WORKSPACE_ORIGIN: https://${APP_DOMAIN:-app.yesri.fun}",
      );
    },
  );
});
