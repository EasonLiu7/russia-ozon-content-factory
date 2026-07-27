import { StyleProvider } from "@ant-design/cssinjs";
import { ConfigProvider } from "antd";
import { ChevronLeft, ChevronRight, Sparkles } from "lucide-react";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type PropsWithChildren,
} from "react";
import { matchPath, NavLink, useLocation } from "react-router-dom";

import { useMediaQuery } from "@/shared/hooks/use-media-query";
import { cn } from "@/shared/lib/cn";

import { resolveNavigationItems } from "./navigation";
import { APP_THEME } from "./theme";

type AppShellProps = PropsWithChildren<{
  capabilities?: readonly string[];
  productId?: string;
}>;

const NARROW_VIEWPORT_QUERY = "(max-width: 900px)";

function productIdFromPath(pathname: string): string | undefined {
  return matchPath("/products/:productId/skus", pathname)?.params.productId;
}

export function AppShell({
  capabilities,
  children,
  productId,
}: AppShellProps) {
  const narrowViewport = useMediaQuery(NARROW_VIEWPORT_QUERY);
  const [collapsed, setCollapsed] = useState(narrowViewport);
  const previousNarrowViewport = useRef(narrowViewport);
  const location = useLocation();
  const navigationGroups = useMemo(
    () =>
      resolveNavigationItems({
        capabilities,
        productId: productId ?? productIdFromPath(location.pathname),
      }),
    [capabilities, location.pathname, productId],
  );

  useEffect(() => {
    if (previousNarrowViewport.current === narrowViewport) {
      return;
    }
    previousNarrowViewport.current = narrowViewport;
    setCollapsed(narrowViewport);
  }, [narrowViewport]);

  return (
    <StyleProvider layer>
      <ConfigProvider theme={APP_THEME}>
        <div
          className={cn("gx-app-shell", collapsed && "gx-app-shell--collapsed")}
        >
          <aside className="gx-sidebar" id="erp-navigation-panel">
            <nav aria-label="ERP 主导航" className="gx-navigation">
              {navigationGroups.map((group) => (
                <section className="gx-nav-group" key={group.id}>
                  <h2 className="gx-nav-group__label">{group.label}</h2>
                  <ul className="gx-nav-group__items">
                    {group.items.map((navigationItem) => {
                      const Icon = navigationItem.icon;
                      if (!navigationItem.disabled && navigationItem.route) {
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
                              to={navigationItem.route}
                            >
                              <Icon aria-hidden="true" size={17} />
                              <span className="gx-nav-item__label">
                                {navigationItem.label}
                              </span>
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
                            <Icon aria-hidden="true" size={17} />
                            <span className="gx-nav-item__label">
                              {navigationItem.label}
                            </span>
                            <span className="gx-nav-item__status">{reason}</span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              ))}
            </nav>
          </aside>

          <div className="gx-workspace">
            <header className="gx-header">
              <div className="gx-brand">
                <span aria-hidden="true" className="gx-brand__mark">
                  <Sparkles size={18} />
                </span>
                <span className="gx-brand__name">光序 ERP</span>
              </div>
              <div className="gx-header__actions">
                <span
                  aria-label="当前业务空间"
                  aria-readonly="true"
                  className="gx-business-space"
                  role="status"
                >
                  俄罗斯 / Ozon
                </span>
                <button
                  aria-controls="erp-navigation-panel"
                  aria-expanded={!collapsed}
                  aria-label={collapsed ? "展开导航" : "折叠导航"}
                  className="gx-collapse-button"
                  onClick={() => setCollapsed((current) => !current)}
                  type="button"
                >
                  {collapsed ? (
                    <ChevronRight aria-hidden="true" size={18} />
                  ) : (
                    <ChevronLeft aria-hidden="true" size={18} />
                  )}
                </button>
              </div>
            </header>
            <div className="gx-content">{children}</div>
          </div>
        </div>
      </ConfigProvider>
    </StyleProvider>
  );
}
