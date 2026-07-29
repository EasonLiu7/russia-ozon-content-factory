import { Bell, CircleHelp, Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

export function GlobalActions({
  accountEmail = "owner@example.com",
  onLogout,
}: {
  accountEmail?: string;
  onLogout?: () => Promise<void> | void;
}) {
  const [accountMenuOpen, setAccountMenuOpen] = useState(false);
  const [logoutPending, setLogoutPending] = useState(false);

  async function handleLogout() {
    if (!onLogout || logoutPending) {
      return;
    }
    setLogoutPending(true);
    try {
      await onLogout();
    } finally {
      setLogoutPending(false);
      setAccountMenuOpen(false);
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
      <div className="gx-account-menu">
        <button
          aria-expanded={accountMenuOpen}
          aria-haspopup="menu"
          aria-label="账户菜单"
          className="gx-account-chip"
          onClick={() => setAccountMenuOpen((current) => !current)}
          title={accountEmail}
          type="button"
        >
          <span aria-hidden="true">{accountEmail.slice(0, 1).toUpperCase()}</span>
          <small>{accountEmail}</small>
        </button>
        {accountMenuOpen ? (
          <div className="gx-account-menu__popover">
            <span>{accountEmail}</span>
            <button
              disabled={!onLogout || logoutPending}
              onClick={() => void handleLogout()}
              type="button"
            >
              {logoutPending ? "正在退出…" : "退出登录"}
            </button>
          </div>
        ) : null}
      </div>
    </div>
  );
}
