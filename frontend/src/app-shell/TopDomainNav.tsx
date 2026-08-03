import { Link } from "react-router";

import type { DomainNavigationItem } from "./domainNavigation";

export function TopDomainNav({
  activeDomainId,
  domains,
  hrefForDomain,
}: {
  activeDomainId: string;
  domains: readonly DomainNavigationItem[];
  hrefForDomain: (domainId: string) => string;
}) {
  return (
    <nav aria-label="ERP 顶部业务域" className="gx-domain-nav">
      <div aria-label="业务域切换">
        {domains.map((domain) => {
          const Icon = domain.icon;
          const selected = activeDomainId === domain.id;
          return (
            <Link
              aria-current={selected ? "page" : undefined}
              className={selected ? "gx-domain-tab gx-domain-tab--active" : "gx-domain-tab"}
              to={hrefForDomain(domain.id)}
              key={domain.id}
            >
              <Icon aria-hidden="true" size={16} />
              <span>{domain.label}</span>
              {domain.status === "BETA" ? <small aria-hidden="true">BETA</small> : null}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
