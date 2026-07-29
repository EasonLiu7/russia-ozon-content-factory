import type { KeyboardEvent } from "react";

import type { DomainNavigationItem } from "./domainNavigation";

export function TopDomainNav({
  activeDomainId,
  domains,
  onSelect,
}: {
  activeDomainId: string;
  domains: readonly DomainNavigationItem[];
  onSelect: (domainId: string) => void;
}) {
  function handleKeyDown(
    event: KeyboardEvent<HTMLButtonElement>,
    currentIndex: number,
  ) {
    let nextIndex: number | undefined;
    if (event.key === "ArrowRight") {
      nextIndex = (currentIndex + 1) % domains.length;
    } else if (event.key === "ArrowLeft") {
      nextIndex = (currentIndex - 1 + domains.length) % domains.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = domains.length - 1;
    }

    if (nextIndex === undefined) {
      return;
    }

    event.preventDefault();
    const tabs = event.currentTarget
      .closest('[role="tablist"]')
      ?.querySelectorAll<HTMLButtonElement>('[role="tab"]');
    tabs?.[nextIndex]?.focus();
    onSelect(domains[nextIndex].id);
  }

  return (
    <nav aria-label="ERP 顶部容器" className="gx-domain-nav">
      <div
        aria-label="顶部容器切换"
        aria-orientation="horizontal"
        role="tablist"
      >
        {domains.map((domain, index) => {
          const Icon = domain.icon;
          const selected = activeDomainId === domain.id;
          return (
            <button
              aria-selected={selected}
              className={selected ? "gx-domain-tab gx-domain-tab--active" : "gx-domain-tab"}
              key={domain.id}
              onKeyDown={(event) => handleKeyDown(event, index)}
              onClick={() => onSelect(domain.id)}
              role="tab"
              tabIndex={selected ? 0 : -1}
              type="button"
            >
              <Icon aria-hidden="true" size={16} />
              <span>{domain.label}</span>
              {domain.status === "BETA" ? <small aria-hidden="true">BETA</small> : null}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
