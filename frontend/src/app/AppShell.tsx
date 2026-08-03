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
import { Link, matchPath, useLocation } from "react-router";

import { ContextBar } from "@/app-shell/ContextBar";
import {
  DOMAIN_NAVIGATION,
  capabilityIdForPath,
  domainLandingRoute,
  domainForPath,
} from "@/app-shell/domainNavigation";
import { GlobalActions } from "@/app-shell/GlobalActions";
import { TopDomainNav } from "@/app-shell/TopDomainNav";
import { useOptionalOrganization } from "@/features/organization/OrganizationProvider";
import { useMediaQuery } from "@/shared/hooks/use-media-query";
import { cn } from "@/shared/lib/cn";

import { resolveAccountManagementSections } from "./accountManagementNavigation";
import {
  filterOperationalNavigationGroups,
  resolveNavigationItems,
  type ResolvedNavigationGroup,
  type ResolvedNavigationItem,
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
    matchPath("/workspace/products/:productId/facts", pathname) ??
    matchPath(
      "/o/:organizationSlug/w/:workspaceSlug/products/:productId/skus",
      pathname,
    ) ??
    matchPath(
      "/o/:organizationSlug/w/:workspaceSlug/products/:productId/facts",
      pathname,
    )
  )?.params.productId;
}

function workspaceRoute(pathname: string): string {
  return pathname.replace(/^\/o\/[^/]+\/w\/[^/]+/, "/workspace");
}

function isNavigationItemActive(
  item: ResolvedNavigationItem,
  pathname: string,
): boolean {
  if (!item.route) return false;
  const currentRoute = workspaceRoute(pathname);
  const itemRoute = workspaceRoute(item.route);
  if (currentRoute !== itemRoute) return false;
  const owner = capabilityIdForPath(currentRoute);
  return owner ? owner === item.id : true;
}

function navigationStatusLabel(item: ResolvedNavigationItem): string | null {
  if (
    item.availability === "PLANNED" ||
    item.implementationStatus === "NOT_IMPLEMENTED"
  ) {
    return "规划中";
  }
  if (item.disabledReason === "当前账号能力不足") return "无权限";
  if (item.availability === "CONTEXTUAL") return "需上下文";
  if (item.implementationStatus === "PARTIAL") return "部分可用";
  return null;
}

function filterGroups(
  groups: readonly ResolvedNavigationGroup[],
  predicate: (item: ResolvedNavigationItem) => boolean,
): ResolvedNavigationGroup[] {
  return groups
    .map((group) => ({
      ...group,
      items: group.items.filter(predicate),
    }))
    .filter(({ items }) => items.length > 0);
}

function NavigationGroups({
  groups,
  groupHeadingSuffix,
  pathname,
  showDomainHeadings = true,
}: {
  groups: readonly ResolvedNavigationGroup[];
  groupHeadingSuffix?: string;
  pathname: string;
  showDomainHeadings?: boolean;
}) {
  const domains = [
    ...new Map(
      groups.map((group) => [
        group.domainId,
        {
          id: group.domainId,
          label: group.domainLabel,
          groups: groups.filter(
            (candidate) => candidate.domainId === group.domainId,
          ),
        },
      ]),
    ).values(),
  ];

  return domains.map((domain) => (
    <section className="gx-nav-domain" key={domain.id}>
      {showDomainHeadings ? (
        <h2 className="gx-nav-domain__label">{domain.label}</h2>
      ) : null}
      {domain.groups.map((group) => (
        <section className="gx-nav-group" key={group.id}>
          <h3 className="gx-nav-group__label">
            {groupHeadingSuffix
              ? `${group.label}（${groupHeadingSuffix}）`
              : group.label}
          </h3>
          <ul className="gx-nav-group__items">
            {group.items.map((item) => {
              const Icon = item.icon;
              const status = navigationStatusLabel(item);
              const accessibleName = status
                ? `${item.label}（${status}）`
                : item.label;

              if (!item.disabled && item.route) {
                const active = isNavigationItemActive(item, pathname);
                return (
                  <li key={item.id}>
                    <Link
                      aria-current={active ? "page" : undefined}
                      aria-label={accessibleName}
                      className={cn(
                        "gx-nav-item",
                        active && "gx-nav-item--active",
                      )}
                      title={accessibleName}
                      to={item.route}
                    >
                      <Icon aria-hidden="true" size={18} />
                      <span className="gx-nav-item__label">{item.label}</span>
                      {status ? (
                        <span className="gx-nav-item__status">{status}</span>
                      ) : null}
                    </Link>
                  </li>
                );
              }

              const reason = item.disabledReason ?? "当前不可用";
              return (
                <li key={item.id}>
                  <button
                    aria-label={`${item.label}（${status ?? reason}：${reason}）`}
                    className="gx-nav-item gx-nav-item--disabled"
                    disabled
                    title={`${item.label} · ${reason}`}
                    type="button"
                  >
                    <Icon aria-hidden="true" size={18} />
                    <span className="gx-nav-item__label">{item.label}</span>
                    <span className="gx-nav-item__status">
                      {status ?? reason}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </section>
  ));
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
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const previousNarrowViewport = useRef(narrowViewport);
  const location = useLocation();
  const organization = useOptionalOrganization();
  const routePrefix = organization?.path("") ?? "/workspace";
  const routeDomain = domainForPath(location.pathname);
  const [activeDomainId, setActiveDomainId] = useState(
    routeDomain?.id ?? DOMAIN_NAVIGATION[0].id,
  );
  const activeDomain =
    DOMAIN_NAVIGATION.find(({ id }) => id === activeDomainId) ??
    DOMAIN_NAVIGATION[0];
  const resolvedNavigationGroups = useMemo(
    () =>
      resolveNavigationItems({
        capabilities,
        productId: productId ?? productIdFromPath(location.pathname),
        routePrefix,
      }),
    [capabilities, location.pathname, productId, routePrefix],
  );
  const operationalNavigationGroups = useMemo(
    () => filterOperationalNavigationGroups(resolvedNavigationGroups),
    [resolvedNavigationGroups],
  );
  const navigationGroups = useMemo(
    () =>
      filterGroups(
        operationalNavigationGroups,
        (item) => item.navigationAreaId === activeDomain.id,
      ),
    [activeDomain.id, operationalNavigationGroups],
  );
  const primaryGroups = useMemo(
    () =>
      filterGroups(
        navigationGroups,
        (item) => item.navigationTier === "PRIMARY",
      ),
    [navigationGroups],
  );
  const advancedGroups = useMemo(
    () =>
      filterGroups(
        navigationGroups,
        (item) => item.navigationTier === "ADVANCED",
      ),
    [navigationGroups],
  );
  const accountManagementSections = useMemo(
    () =>
      resolveAccountManagementSections({
        capabilities: capabilities ?? [],
        routePrefix,
      }),
    [capabilities, routePrefix],
  );

  useEffect(() => {
    if (routeDomain) setActiveDomainId(routeDomain.id);
  }, [routeDomain]);

  useEffect(() => {
    if (previousNarrowViewport.current === narrowViewport) return;
    previousNarrowViewport.current = narrowViewport;
    setCollapsed(narrowViewport);
  }, [narrowViewport]);

  const advancedCount = advancedGroups.reduce(
    (total, group) => total + group.items.length,
    0,
  );
  const advancedHasActiveItem = advancedGroups.some((group) =>
    group.items.some((item) => isNavigationItemActive(item, location.pathname)),
  );

  useEffect(() => {
    if (advancedHasActiveItem) setAdvancedOpen(true);
  }, [advancedHasActiveItem]);

  return (
    <StyleProvider layer>
      <ConfigProvider theme={APP_THEME}>
        <div className={cn("gx-app-shell", collapsed && "gx-app-shell--collapsed")}>
          <header className="gx-header">
            <div className="gx-brand">
              <span aria-hidden="true" className="gx-brand__mark">光</span>
              <span>
                <span className="gx-brand__name">光序 ERP</span>
                <small>COMMERCE OS</small>
              </span>
            </div>
            <TopDomainNav
              activeDomainId={routeDomain?.id ?? ""}
              domains={DOMAIN_NAVIGATION}
              hrefForDomain={(domainId) =>
                domainLandingRoute(domainId, routePrefix) ?? routePrefix
              }
            />
            <GlobalActions
              accountEmail={accountEmail}
              businessSpaceName={organization?.businessSpaceName ?? "未选择业务空间"}
              narrowViewport={narrowViewport}
              onLogout={onLogout}
              organizationName={organization?.organizationName ?? "未选择组织"}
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
                {collapsed ? <ChevronRight aria-hidden="true" size={17} /> : <ChevronLeft aria-hidden="true" size={17} />}
              </button>
            </div>
            <nav aria-label="ERP 主导航" className="gx-navigation">
              <NavigationGroups groups={primaryGroups} pathname={location.pathname} />
              {advancedCount > 0 ? (
                <details
                  className="gx-nav-disclosure"
                  onToggle={(event) => setAdvancedOpen(event.currentTarget.open)}
                  open={advancedOpen}
                >
                  <summary aria-label={`进阶工具，${advancedCount} 项`}>
                    <span>进阶工具</span>
                    <small>{advancedCount}</small>
                  </summary>
                  <NavigationGroups
                    groups={advancedGroups}
                    groupHeadingSuffix="进阶"
                    pathname={location.pathname}
                    showDomainHeadings={false}
                  />
                </details>
              ) : null}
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
