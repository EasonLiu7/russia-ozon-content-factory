/**
 * SPDX-License-Identifier: MIT
 * Adapted from https://github.com/magicuidesign/magicui
 * Commit: 8e5e9eb7c2a7e7ac1440f413b847d7ddb9c67e0a
 * Upstream path: apps/www/registry/magicui/magic-card.tsx
 */
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type PointerEvent,
  type ReactNode,
} from "react";
import {
  motion,
  useMotionTemplate,
  useMotionValue,
  type HTMLMotionProps,
} from "motion/react";

import { cn } from "@/shared/lib/cn";

type MagicCardProps = Omit<HTMLMotionProps<"div">, "children"> & {
  children?: ReactNode;
  gradientSize?: number;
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

export function MagicCard({
  children,
  className,
  gradientSize = 220,
  onPointerLeave,
  onPointerMove,
  style,
  ...props
}: MagicCardProps) {
  const reduceMotion = usePrefersReducedMotion();
  const mouseX = useMotionValue(-gradientSize);
  const mouseY = useMotionValue(-gradientSize);
  const gradientSizeRef = useRef(gradientSize);
  gradientSizeRef.current = gradientSize;

  const reset = useCallback(() => {
    const offscreen = -gradientSizeRef.current;
    mouseX.set(offscreen);
    mouseY.set(offscreen);
  }, [mouseX, mouseY]);

  const handlePointerMove = useCallback(
    (event: PointerEvent<HTMLDivElement>) => {
      onPointerMove?.(event);
      if (reduceMotion) {
        return;
      }
      const bounds = event.currentTarget.getBoundingClientRect();
      mouseX.set(event.clientX - bounds.left);
      mouseY.set(event.clientY - bounds.top);
    },
    [mouseX, mouseY, onPointerMove, reduceMotion],
  );

  const movingBackground = useMotionTemplate`
    radial-gradient(${gradientSize}px circle at ${mouseX}px ${mouseY}px,
      var(--gx-magic-highlight),
      transparent 72%
    )
  `;

  return (
    <motion.div
      className={cn("gx-magic-card", className)}
      data-motion={reduceMotion ? "disabled" : "enabled"}
      data-testid="magic-card"
      onPointerLeave={(event) => {
        onPointerLeave?.(event);
        reset();
      }}
      onPointerMove={handlePointerMove}
      style={{
        ...style,
        background: reduceMotion ? "var(--gx-surface)" : movingBackground,
      }}
      {...props}
    >
      <span aria-hidden="true" className="gx-magic-card__surface" />
      <div className="gx-magic-card__content">{children}</div>
    </motion.div>
  );
}
