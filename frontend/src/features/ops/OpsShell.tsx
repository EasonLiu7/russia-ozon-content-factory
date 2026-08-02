import { useQueryClient } from "@tanstack/react-query";
import { Activity, Boxes, ClipboardList, LogOut, ShieldCheck } from "lucide-react";
import { NavLink, Outlet, useNavigate } from "react-router";

import { sessionQueryKey } from "@/app/queryClient";
import { logout } from "@/features/auth/api";
import type { AuthenticatedUser } from "@/features/auth/types";

export function OpsShell() {
  const queryClient = useQueryClient();
  const session = queryClient.getQueryData<AuthenticatedUser>(sessionQueryKey);
  const navigate = useNavigate();

  async function handleLogout() {
    await logout(queryClient);
    navigate("/login", { replace: true });
  }

  return (
    <div className="gx-ops-shell">
      <header className="gx-ops-header">
        <NavLink className="gx-ops-brand" to="/ops">
          <span aria-hidden="true">光</span>
          <span>
            <strong>光序 OPS</strong>
            <small>INTERNAL OPERATIONS</small>
          </span>
        </NavLink>
        <nav aria-label="OPS 主导航">
          <NavLink to="/ops" end>
            <Activity aria-hidden="true" size={18} />
            运行概览
          </NavLink>
          <NavLink to="/ops/product-requirements/sourcing">
            <ClipboardList aria-hidden="true" size={18} />
            选品与采集流程
          </NavLink>
          <NavLink to="/ops/product-requirements/candidate-products">
            <Boxes aria-hidden="true" size={18} />
            商品生产与发布流程
          </NavLink>
          <NavLink to="/ops/account/security">
            <ShieldCheck aria-hidden="true" size={18} />
            账号与安全
          </NavLink>
        </nav>
        <div className="gx-ops-account">
          <span>{session?.email}</span>
          <button onClick={() => void handleLogout()} type="button">
            <LogOut aria-hidden="true" size={17} />
            退出
          </button>
        </div>
      </header>
      <main className="gx-ops-main">
        <Outlet />
      </main>
    </div>
  );
}
