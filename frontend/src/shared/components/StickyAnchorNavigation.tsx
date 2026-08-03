import { useEffect, useState } from "react";

import { cn } from "@/shared/lib/cn";

export type StickyAnchorItem = {
  id: string;
  label: string;
};

type StickyAnchorNavigationProps = {
  ariaLabel: string;
  className?: string;
  items: readonly StickyAnchorItem[];
};

function hashTarget(items: readonly StickyAnchorItem[]) {
  const rawHash = window.location.hash.slice(1);
  if (!rawHash) return undefined;
  try {
    const decoded = decodeURIComponent(rawHash);
    return items.some(({ id }) => id === decoded) ? decoded : undefined;
  } catch {
    return undefined;
  }
}

export function StickyAnchorNavigation({
  ariaLabel,
  className,
  items,
}: StickyAnchorNavigationProps) {
  const [activeId, setActiveId] = useState(
    () => hashTarget(items) ?? items[0]?.id ?? "",
  );

  useEffect(() => {
    const syncHash = () => {
      const nextId = hashTarget(items);
      if (nextId) setActiveId(nextId);
    };
    window.addEventListener("hashchange", syncHash);
    return () => window.removeEventListener("hashchange", syncHash);
  }, [items]);

  useEffect(() => {
    const sections = items
      .map(({ id }) => document.getElementById(id))
      .filter((section): section is HTMLElement => section !== null);
    if (sections.length === 0) return;

    if (typeof IntersectionObserver === "function") {
      const observer = new IntersectionObserver(
        (entries) => {
          const visible = entries
            .filter(({ isIntersecting }) => isIntersecting)
            .sort(
              (left, right) =>
                Math.abs(left.boundingClientRect.top) -
                Math.abs(right.boundingClientRect.top),
            );
          const nextId = visible[0]?.target.id;
          if (nextId) setActiveId(nextId);
        },
        {
          rootMargin: "-18% 0px -68% 0px",
          threshold: [0, 0.1, 0.5, 1],
        },
      );
      sections.forEach((section) => observer.observe(section));
      return () => observer.disconnect();
    }

    const syncScroll = () => {
      const activationLine = Math.min(window.innerHeight * 0.3, 180);
      let nextId = sections[0].id;
      for (const section of sections) {
        if (section.getBoundingClientRect().top <= activationLine) {
          nextId = section.id;
        } else {
          break;
        }
      }
      setActiveId(nextId);
    };
    syncScroll();
    window.addEventListener("scroll", syncScroll, { passive: true });
    return () => window.removeEventListener("scroll", syncScroll);
  }, [items]);

  return (
    <nav
      aria-label={ariaLabel}
      className={cn("gx-sticky-anchor-navigation", className)}
    >
      {items.map((item) => (
        <a
          aria-current={activeId === item.id ? "location" : undefined}
          href={`#${item.id}`}
          key={item.id}
          onClick={() => setActiveId(item.id)}
        >
          {item.label}
        </a>
      ))}
    </nav>
  );
}
