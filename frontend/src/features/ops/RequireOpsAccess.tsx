import { Alert } from "antd";
import { useQuery } from "@tanstack/react-query";
import { Outlet } from "react-router-dom";

import { sessionQueryKey } from "@/app/queryClient";
import { getCurrentUser } from "@/features/auth/api";

export function RequireOpsAccess() {
  const session = useQuery({
    queryFn: getCurrentUser,
    queryKey: sessionQueryKey,
    retry: false,
  });

  if (!session.data?.capabilities.includes("ops:access")) {
    return (
      <main className="gx-ops-denied">
        <Alert
          type="error"
          showIcon
          title="当前账号没有 OPS 管理权限"
          description="请使用独立的光序 OPS 管理账号登录。"
        />
      </main>
    );
  }
  return <Outlet />;
}
