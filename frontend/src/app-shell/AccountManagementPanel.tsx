import { Link } from "react-router";

import type { AccountManagementSection } from "@/app/accountManagementNavigation";
import { cn } from "@/shared/lib/cn";

export function AccountManagementPanel({
  accountEmail,
  businessSpaceName,
  logoutPending,
  narrowViewport,
  onLogout,
  onNavigate,
  organizationName,
  sections,
}: {
  accountEmail: string;
  businessSpaceName: string;
  logoutPending: boolean;
  narrowViewport: boolean;
  onLogout: () => void;
  onNavigate: () => void;
  organizationName: string;
  sections: readonly AccountManagementSection[];
}) {
  return (
    <section
      aria-label="账户与组织管理"
      aria-modal={narrowViewport}
      className={cn(
        "gx-account-management",
        narrowViewport && "gx-account-management--drawer",
      )}
      id="account-management-panel"
      role="dialog"
    >
      <header className="gx-account-management__context">
        <span className="gx-account-management__avatar" aria-hidden="true">
          {accountEmail.slice(0, 1).toUpperCase()}
        </span>
        <div>
          <strong>{organizationName}</strong>
          <span>{businessSpaceName}</span>
          <small>{accountEmail}</small>
        </div>
      </header>

      <div className="gx-account-management__account-model">
        <strong>主账号与子账号</strong>
        <p>
          目标模型为注册账号默认成为主账号，并可添加子账号。当前成员与邀请仅部分可用；完全自定义角色、权限矩阵和可修改的角色预设仍处于规划中，现有固定角色不会伪装为完整权限系统。
        </p>
      </div>

      <div className="gx-account-management__sections">
        {sections.map((section) => (
          <section
            className="gx-account-management__section"
            key={section.id}
          >
            <h2>{section.label}</h2>
            <div className="gx-account-management__entries">
              {section.entries.map((entry) =>
                entry.route ? (
                  <Link
                    className="gx-account-management__entry"
                    key={entry.id}
                    onClick={onNavigate}
                    to={entry.route}
                  >
                    <span>{entry.label}</span>
                    <small data-state={entry.state}>{entry.stateLabel}</small>
                  </Link>
                ) : (
                  <button
                    aria-label={`${entry.label}，${entry.stateLabel}`}
                    className="gx-account-management__entry"
                    disabled
                    key={entry.id}
                    type="button"
                  >
                    <span>{entry.label}</span>
                    <small data-state={entry.state}>{entry.stateLabel}</small>
                  </button>
                ),
              )}
            </div>
          </section>
        ))}
      </div>

      <button
        className="gx-account-management__logout"
        disabled={logoutPending}
        onClick={onLogout}
        type="button"
      >
        {logoutPending ? "正在退出…" : "退出登录"}
      </button>
    </section>
  );
}
