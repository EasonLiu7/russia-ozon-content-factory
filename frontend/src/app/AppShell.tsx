import { StyleProvider } from "@ant-design/cssinjs";
import { ConfigProvider } from "antd";
import { ChevronLeft, ChevronRight } from "lucide-react";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type PropsWithChildren,
} from "react";
import {
  matchPath,
  NavLink,
  useLocation,
  useNavigate,
} from "react-router";

import { ContextBar } from "@/app-shell/ContextBar";
import {
  DOMAIN_NAVIGATION,
  domainForPath,
} from "@/app-shell/domainNavigation";
import { GlobalActions } from "@/app-shell/GlobalActions";
import { TopDomainNav } from "@/app-shell/TopDomainNav";
import { useMediaQuery } from "@/shared/hooks/use-media-query";
import { cn } from "@/shared/lib/cn";
import { useOptionalOrganization } from "@/features/organization/OrganizationProvider";

import { resolveAccountManagementSections } from "./accountManagementNavigation";
import {
  filterOperationalNavigationGroups,
  NAVIGATION_DOMAINS,
  resolveNavigationItems,
} from "./navigation";
import { APP_THEME } from "./theme";

type AppShellProps = PropsWithChildren<{
  accountEmail?: string;
  capabilities?: readonly string[];
  onLogout?: () => Promise<void> | void;
  productId?: string;
}>;

const NARROW_VIEWPORT_QUERY = "(max-width: 900px)";

function productIdFromPath(pathname: string): string | undefined {
  return (
    matchPath("/workspace/products/:productId/skus", pathname) ??
    matchPath("/o/:organizationSlug/w/:workspaceSlug/products/:productId/skus", pathname)
  )?.params.productId;
}

export function AppShell({
  accountEmail,
  capabilities,
  children,
  onLogout,
  productId,
}: AppShellProps) {
  const narrowViewport = useMediaQuery(NARROW_VIEWPORT_QUERY);
  const [collapsed, setCollapsed] = useState(narrowViewport);
  const previousNarrowViewport = useRef(narrowViewport);
  const location = useLocation();
  const organization = useOptionalOrganization();
  const routePrefix = organization?.path("") ?? "/workspace";
  const navigate = useNavigate();
  const routeDomain = domainForPath(location.pathname);
  const [activeDomainId, setActiveDomainId] = useState(routeDomain.id);
  const activeDomain =
    DOMAIN_NAVIGATION.find(({ id }) => id === activeDomainId) ?? routeDomain;
  const resolvedNavigationGroups = useMemo(
    () =>
      resolveNavigationItems({
        capabilities,
        productId: productId ?? productIdFromPath(location.pathname),
        routePrefix,
      }),
    [capabilities, location.pathname, productId, routePrefix],
  );
  const navigationGroups = useMemo(
    () =>
      filterOperationalNavigationGroups(resolvedNavigationGroups).filter(
        (group) => activeDomain.groups.includes(group.id),
      ),
    [activeDomain.groups, resolvedNavigationGroups],
  );
  const accountManagementSections = useMemo(
    () =>
      resolveAccountManagementSections({
        capabilities: capabilities ?? [],
        routePrefix,
      }),
    [capabilities, routePrefix],
  );
  const navigationDomains = useMemo(
    () =>
      NAVIGATION_DOMAINS.filter(
        (domain) => domain.containerId === activeDomain.id,
      ).map((domain) => ({
        ...domain,
        groups: navigationGroups.filter(
          (group) => group.domainId === domain.id,
        ),
      })),
    [activeDomain.id, navigationGroups],
  );

  useEffect(() => {
    setActiveDomainId(routeDomain.id);
  }, [routeDomain.id]);

  useEffect(() => {
    if (previousNarrowViewport.current === narrowViewport) {
      return;
    }
    previousNarrowViewport.current = narrowViewport;
    setCollapsed(narrowViewport);
  }, [narrowViewport]);

  function selectDomain(domainId: string) {
    setActiveDomainId(domainId);
    const selectedDomain = DOMAIN_NAVIGATION.find(({ id }) => id === domainId);
    if (!selectedDomain) {
      return;
    }
    const firstRoute = filterOperationalNavigationGroups(
      resolveNavigationItems({
        capabilities,
        productId: productId ?? productIdFromPath(location.pathname),
        routePrefix,
      }),
    )
      .filter((group) => selectedDomain.groups.includes(group.id))
      .flatMap((group) => group.items)
      .find((item) => !item.disabled && item.route)?.route;
    if (firstRoute) {
      void navigate(firstRoute);
    }
  }

  return (
    <StyleProvider layer>
      <ConfigProvider theme={APP_THEME}>
        <div
          className={cn("gx-app-shell", collapsed && "gx-app-shell--collapsed")}
        >
          <header className="gx-header">
            <div className="gx-brand">
              <span aria-hidden="true" className="gx-brand__mark">
                光
              </span>
              <span>
                <span className="gx-brand__name">光序 ERP</span>
                <small>COMMERCE OS</small>
              </span>
            </div>
            <TopDomainNav
              activeDomainId={activeDomain.id}
              domains={DOMAIN_NAVIGATION}
              onSelect={selectDomain}
            />
            <GlobalActions
              accountEmail={accountEmail}
              businessSpaceName={
                organization?.businessSpaceName ?? "未选择业务空间"
              }
              narrowViewport={narrowViewport}
              onLogout={onLogout}
              organizationName={
                organization?.organizationName ?? "未选择组织"
              }
              sections={accountManagementSections}
            />
          </header>

          <aside className="gx-sidebar" id="erp-navigation-panel">
            <div className="gx-sidebar__heading">
              <span>{activeDomain.label}</span>
              <button
                aria-controls="erp-navigation-panel"
                aria-expanded={!collapsed}
                aria-label={collapsed ? "展开导航" : "折叠导航"}
                className="gx-collapse-button"
                onClick={() => setCollapsed((current) => !current)}
                type="button"
              >
                {collapsed ? (
                  <ChevronRight aria-hidden="true" size={17} />
                ) : (
                  <ChevronLeft aria-hidden="true" size={17} />
                )}
              </button>
            </div>
            <nav aria-label="ERP 主导航" className="gx-navigation">
              {navigationDomains.map((domain) => (
                <section className="gx-nav-domain" key={domain.id}>
                  <h2 className="gx-nav-domain__label">{domain.label}</h2>
                  {domain.groups.map((group) => (
                    <section className="gx-nav-group" key={group.id}>
                      <h3 className="gx-nav-group__label">{group.label}</h3>
                      <ul className="gx-nav-group__items">
                        {group.items.map((navigationItem) => {
                          const Icon = navigationItem.icon;
                          if (
                            !navigationItem.disabled &&
                            navigationItem.route
                          ) {
                            return (
                              <li key={navigationItem.id}>
                                <NavLink
                                  aria-label={navigationItem.label}
                                  className={({ isActive }) =>
                                    cn(
                                      "gx-nav-item",
                                      isActive && "gx-nav-item--active",
                                    )
                                  }
                                  title={navigationItem.label}
                                  to={navigationItem.route}
                                >
                                  <Icon aria-hidden="true" size={18} />
                                  <span className="gx-nav-item__label">
                                    {navigationItem.label}
                                  </span>
                                  {navigationItem.implementationStatus !==
                                  "IMPLEMENTED" ? (
                                    <span className="gx-nav-item__status">
                                      {navigationItem.implementationStatus ===
                                      "NOT_IMPLEMENTED"
                                        ? "未实现"
                                        : "部分实现"}
                                    </span>
                                  ) : null}
                                </NavLink>
                              </li>
                            );
                          }

                          const reason =
                            navigationItem.disabledReason ?? "当前不可用";
                          return (
                            <li key={navigationItem.id}>
                              <button
                                aria-label={`${navigationItem.label}，${reason}`}
                                className="gx-nav-item gx-nav-item--disabled"
                                disabled
                                title={`${navigationItem.label} · ${reason}`}
                                type="button"
                              >
                                <Icon aria-hidden="true" size={18} />
                                <span className="gx-nav-item__label">
                                  {navigationItem.label}
                                </span>
                                <span className="gx-nav-item__status">
                                  {reason}
                                </span>
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                    </section>
                  ))}
                </section>
              ))}
            </nav>
          </aside>

          <div className="gx-workspace">
            <ContextBar />
            <div className="gx-content">{children}</div>
          </div>
        </div>
      </ConfigProvider>
    </StyleProvider>
  );
}
