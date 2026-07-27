/**
 * SPDX-License-Identifier: MIT
 * Adapted from https://github.com/magicuidesign/magicui
 * Commit: 8e5e9eb7c2a7e7ac1440f413b847d7ddb9c67e0a
 * Upstream path: apps/www/registry/magicui/shine-border.tsx
 */
import {
  useEffect,
  useState,
  type CSSProperties,
  type HTMLAttributes,
  type ReactNode,
} from "react";

import { cn } from "@/shared/lib/cn";

type ShineBorderProps = Omit<HTMLAttributes<HTMLDivElement>, "children"> & {
  borderWidth?: number;
  children?: ReactNode;
  duration?: number;
};

function usePrefersReducedMotion() {
  const [reduceMotion, setReduceMotion] = useState(
    () =>
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
  );

  useEffect(() => {
    const media = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    if (!media) {
      return;
    }
    const update = () => setReduceMotion(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  return reduceMotion;
}

export function ShineBorder({
  borderWidth = 1,
  children,
  className,
  duration = 8,
  style,
  ...props
}: ShineBorderProps) {
  const reduceMotion = usePrefersReducedMotion();
  const customProperties = {
    "--gx-shine-border-width": `${borderWidth}px`,
    "--gx-shine-duration": `${duration}s`,
  } as CSSProperties;

  return (
    <div
      className={cn("gx-shine-border", className)}
      data-motion={reduceMotion ? "disabled" : "enabled"}
      data-testid="shine-border"
      style={{ ...customProperties, ...style }}
      {...props}
    >
      <span
        aria-hidden="true"
        className={cn(
          "gx-shine-border__effect",
          reduceMotion && "gx-shine-border__effect--static",
        )}
      />
      <div className="gx-shine-border__content">{children}</div>
    </div>
  );
}
