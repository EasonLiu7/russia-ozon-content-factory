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
  return (
    <nav aria-label="ERP 顶部容器" className="gx-domain-nav">
      <div role="tablist" aria-label="顶部容器切换">
        {domains.map((domain) => {
          const Icon = domain.icon;
          const selected = activeDomainId === domain.id;
          return (
            <button
              aria-selected={selected}
              className={selected ? "gx-domain-tab gx-domain-tab--active" : "gx-domain-tab"}
              key={domain.id}
              onClick={() => onSelect(domain.id)}
              role="tab"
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
