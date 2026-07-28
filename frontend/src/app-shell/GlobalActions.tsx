import { Bell, CircleHelp, Search } from "lucide-react";

export function GlobalActions({
  accountEmail = "owner@example.com",
}: {
  accountEmail?: string;
}) {
  return (
    <div aria-label="账号与全局操作" className="gx-global-actions">
      <button aria-label="全局搜索" type="button">
        <Search aria-hidden="true" size={18} />
      </button>
      <button aria-label="帮助中心" type="button">
        <CircleHelp aria-hidden="true" size={18} />
      </button>
      <button aria-label="通知" type="button">
        <Bell aria-hidden="true" size={18} />
      </button>
      <span className="gx-account-chip" title={accountEmail}>
        <span aria-hidden="true">{accountEmail.slice(0, 1).toUpperCase()}</span>
        <small>{accountEmail}</small>
      </span>
    </div>
  );
}
