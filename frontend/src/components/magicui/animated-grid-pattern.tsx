/**
 * SPDX-License-Identifier: MIT
 * Adapted from https://github.com/magicuidesign/magicui
 * Commit: 8e5e9eb7c2a7e7ac1440f413b847d7ddb9c67e0a
 * Upstream path: apps/www/registry/magicui/animated-grid-pattern.tsx
 */
import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type ComponentPropsWithoutRef,
} from "react";
import { motion } from "motion/react";

import { cn } from "@/shared/lib/cn";

export type AnimatedGridPatternProps = ComponentPropsWithoutRef<"svg"> & {
  width?: number;
  height?: number;
  x?: number;
  y?: number;
  strokeDasharray?: number;
  numSquares?: number;
  maxOpacity?: number;
  duration?: number;
  repeatDelay?: number;
};

type Square = {
  id: number;
  iteration: number;
  position: [number, number];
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

export function AnimatedGridPattern({
  width = 40,
  height = 40,
  x = -1,
  y = -1,
  strokeDasharray = 0,
  numSquares = 24,
  className,
  maxOpacity = 0.35,
  duration = 4,
  repeatDelay = 0.5,
  ...props
}: AnimatedGridPatternProps) {
  const patternId = useId();
  const reduceMotion = usePrefersReducedMotion();
  const containerRef = useRef<SVGSVGElement | null>(null);
  const [dimensions, setDimensions] = useState({ height: 0, width: 0 });
  const [squares, setSquares] = useState<Square[]>([]);

  const getPosition = useCallback(
    (): [number, number] => [
      Math.floor((Math.random() * dimensions.width) / width),
      Math.floor((Math.random() * dimensions.height) / height),
    ],
    [dimensions.height, dimensions.width, height, width],
  );

  const updateSquarePosition = useCallback(
    (squareId: number) => {
      setSquares((currentSquares) =>
        currentSquares.map((square) =>
          square.id === squareId
            ? {
                ...square,
                iteration: square.iteration + 1,
                position: getPosition(),
              }
            : square,
        ),
      );
    },
    [getPosition],
  );

  useEffect(() => {
    if (!dimensions.width || !dimensions.height || reduceMotion) {
      setSquares([]);
      return;
    }
    setSquares(
      Array.from({ length: numSquares }, (_, id) => ({
        id,
        iteration: 0,
        position: getPosition(),
      })),
    );
  }, [
    dimensions.height,
    dimensions.width,
    getPosition,
    numSquares,
    reduceMotion,
  ]);

  useEffect(() => {
    const element = containerRef.current;
    if (!element || typeof ResizeObserver === "undefined") {
      return;
    }
    const resizeObserver = new ResizeObserver(([entry]) => {
      if (!entry) {
        return;
      }
      setDimensions({
        height: entry.contentRect.height,
        width: entry.contentRect.width,
      });
    });
    resizeObserver.observe(element);
    return () => resizeObserver.disconnect();
  }, []);

  return (
    <svg
      aria-hidden="true"
      className={cn("gx-animated-grid", className)}
      data-motion={reduceMotion ? "disabled" : "enabled"}
      focusable="false"
      ref={containerRef}
      {...props}
    >
      <defs>
        <pattern
          height={height}
          id={patternId}
          patternUnits="userSpaceOnUse"
          width={width}
          x={x}
          y={y}
        >
          <path
            d={`M.5 ${height}V.5H${width}`}
            fill="none"
            strokeDasharray={strokeDasharray}
          />
        </pattern>
      </defs>
      <rect fill={`url(#${patternId})`} height="100%" width="100%" />
      {!reduceMotion && (
        <svg className="gx-animated-grid__squares" x={x} y={y}>
          {squares.map(({ id, iteration, position }, index) => (
            <motion.rect
              animate={{ opacity: maxOpacity }}
              fill="currentColor"
              height={height - 1}
              initial={{ opacity: 0 }}
              key={`${id}-${iteration}`}
              onAnimationComplete={() => updateSquarePosition(id)}
              strokeWidth="0"
              transition={{
                delay: index * 0.1,
                duration,
                repeat: 1,
                repeatDelay,
                repeatType: "reverse",
              }}
              width={width - 1}
              x={position[0] * width + 1}
              y={position[1] * height + 1}
            />
          ))}
        </svg>
      )}
    </svg>
  );
}
