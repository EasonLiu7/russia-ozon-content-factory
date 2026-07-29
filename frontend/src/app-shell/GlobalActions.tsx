import { Bell, CircleHelp, Search } from "lucide-react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { Link } from "react-router-dom";

import type { AccountManagementSection } from "@/app/accountManagementNavigation";

import { AccountManagementPanel } from "./AccountManagementPanel";

export function GlobalActions({
  accountEmail = "owner@example.com",
  businessSpaceName = "未选择业务空间",
  narrowViewport = false,
  onLogout,
  organizationName = "未选择组织",
  sections = [],
}: {
  accountEmail?: string;
  businessSpaceName?: string;
  narrowViewport?: boolean;
  onLogout?: () => Promise<void> | void;
  organizationName?: string;
  sections?: readonly AccountManagementSection[];
}) {
  const [accountMenuOpen, setAccountMenuOpen] = useState(false);
  const [logoutPending, setLogoutPending] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const closeAccountMenu = useCallback(() => {
    setAccountMenuOpen(false);
    requestAnimationFrame(() => triggerRef.current?.focus());
  }, []);

  useEffect(() => {
    if (!accountMenuOpen) {
      return;
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeAccountMenu();
      }
    }
    function handlePointerDown(event: PointerEvent) {
      const target = event.target;
      if (
        target instanceof Node &&
        !menuRef.current?.contains(target) &&
        !triggerRef.current?.contains(target)
      ) {
        closeAccountMenu();
      }
    }
    document.addEventListener("keydown", handleKeyDown);
    document.addEventListener("pointerdown", handlePointerDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("pointerdown", handlePointerDown);
    };
  }, [accountMenuOpen, closeAccountMenu]);

  async function handleLogout() {
    if (!onLogout || logoutPending) {
      return;
    }
    setLogoutPending(true);
    try {
      await onLogout();
    } finally {
      setLogoutPending(false);
      closeAccountMenu();
    }
  }

  return (
    <div aria-label="账号与全局操作" className="gx-global-actions">
      <button
        aria-label="全局搜索（规划中）"
        disabled
        title="全局搜索（规划中）"
        type="button"
      >
        <Search aria-hidden="true" size={18} />
      </button>
      <Link
        aria-label="帮助与路线图"
        title="帮助与路线图"
        to="/roadmap"
      >
        <CircleHelp aria-hidden="true" size={18} />
      </Link>
      <button
        aria-label="通知（规划中）"
        disabled
        title="通知（规划中）"
        type="button"
      >
        <Bell aria-hidden="true" size={18} />
      </button>
      <div className="gx-account-menu" ref={menuRef}>
        <button
          aria-controls="account-management-panel"
          aria-expanded={accountMenuOpen}
          aria-haspopup="dialog"
          aria-label="账户与组织管理"
          className="gx-account-chip"
          onClick={() => setAccountMenuOpen((current) => !current)}
          ref={triggerRef}
          title={accountEmail}
          type="button"
        >
          <span aria-hidden="true">{accountEmail.slice(0, 1).toUpperCase()}</span>
          <small>{accountEmail}</small>
        </button>
        {accountMenuOpen ? (
          <AccountManagementPanel
            accountEmail={accountEmail}
            businessSpaceName={businessSpaceName}
            logoutPending={logoutPending}
            narrowViewport={narrowViewport}
            onLogout={() => void handleLogout()}
            onNavigate={closeAccountMenu}
            organizationName={organizationName}
            sections={sections}
          />
        ) : null}
      </div>
    </div>
  );
}
