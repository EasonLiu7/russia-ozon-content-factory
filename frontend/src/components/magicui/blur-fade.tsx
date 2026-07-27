/**
 * SPDX-License-Identifier: MIT
 * Adapted from https://github.com/magicuidesign/magicui
 * Commit: 8e5e9eb7c2a7e7ac1440f413b847d7ddb9c67e0a
 * Upstream path: apps/www/registry/magicui/blur-fade.tsx
 */
import {
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import {
  AnimatePresence,
  motion,
  type MotionProps,
  type UseInViewOptions,
  type Variants,
} from "motion/react";

type MarginType = UseInViewOptions["margin"];

type BlurFadeProps = MotionProps & {
  children: ReactNode;
  className?: string;
  variant?: {
    hidden: { y: number };
    visible: { y: number };
  };
  duration?: number;
  delay?: number;
  offset?: number;
  direction?: "up" | "down" | "left" | "right";
  inView?: boolean;
  inViewMargin?: MarginType;
  blur?: string;
};

const getFilter = (value: Variants[string]) =>
  typeof value === "function" ? undefined : value.filter;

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

function useElementInView(
  ref: RefObject<HTMLDivElement | null>,
  enabled: boolean,
  margin: MarginType,
) {
  const [visible, setVisible] = useState(!enabled);

  useEffect(() => {
    if (!enabled) {
      setVisible(true);
      return;
    }
    const element = ref.current;
    if (!element || typeof IntersectionObserver === "undefined") {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { rootMargin: margin },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [enabled, margin, ref]);

  return visible;
}

export function BlurFade({
  children,
  className,
  variant,
  duration = 0.4,
  delay = 0,
  offset = 6,
  direction = "down",
  inView = false,
  inViewMargin = "-50px",
  blur = "6px",
  ...props
}: BlurFadeProps) {
  const ref = useRef<HTMLDivElement>(null);
  const reduceMotion = usePrefersReducedMotion();
  const isInView = useElementInView(
    ref,
    inView && !reduceMotion,
    inViewMargin,
  );
  const defaultVariants: Variants = {
    hidden: {
      [direction === "left" || direction === "right" ? "x" : "y"]:
        direction === "right" || direction === "down" ? -offset : offset,
      filter: `blur(${blur})`,
      opacity: 0,
    },
    visible: {
      [direction === "left" || direction === "right" ? "x" : "y"]: 0,
      filter: "blur(0px)",
      opacity: 1,
    },
  };
  const combinedVariants = variant ?? defaultVariants;
  const hiddenFilter = getFilter(combinedVariants.hidden);
  const visibleFilter = getFilter(combinedVariants.visible);
  const shouldTransitionFilter =
    hiddenFilter != null &&
    visibleFilter != null &&
    hiddenFilter !== visibleFilter;

  return (
    <AnimatePresence>
      <motion.div
        animate={reduceMotion ? undefined : isInView ? "visible" : "hidden"}
        className={className}
        data-motion={reduceMotion ? "disabled" : "enabled"}
        data-testid="blur-fade"
        exit={reduceMotion ? undefined : "hidden"}
        initial={reduceMotion ? false : "hidden"}
        ref={ref}
        transition={
          reduceMotion
            ? { duration: 0 }
            : {
                delay: 0.04 + delay,
                duration,
                ease: "easeOut",
                ...(shouldTransitionFilter
                  ? { filter: { duration } }
                  : {}),
              }
        }
        variants={reduceMotion ? undefined : combinedVariants}
        {...props}
      >
        {children}
      </motion.div>
    </AnimatePresence>
  );
}
