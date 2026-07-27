import { useQueryClient } from "@tanstack/react-query";
import { Outlet, Route, Routes } from "react-router-dom";

import { LoginPage } from "@/features/auth/LoginPage";
import type { AuthenticatedUser } from "@/features/auth/types";
import { ImportListPage } from "@/features/imports/ImportListPage";
import { NotFoundPage } from "@/pages/NotFoundPage";

import { AppShell } from "./AppShell";
import { IMPORTS_ROUTE } from "./navigation";
import { sessionQueryKey } from "./queryClient";
import { RequireCapability } from "./RequireCapability";
import { RequireSession } from "./RequireSession";

function ProductSkusRoute() {
  return (
    <main>
      <h1>SKU 制作配置</h1>
    </main>
  );
}

function ProtectedAppShell() {
  const queryClient = useQueryClient();
  const session = queryClient.getQueryData<AuthenticatedUser>(sessionQueryKey);

  return (
    <AppShell capabilities={session?.capabilities}>
      <Outlet />
    </AppShell>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireSession />}>
        <Route element={<ProtectedAppShell />}>
          <Route element={<RequireCapability navigationItemId="imports" />}>
            <Route path={IMPORTS_ROUTE} element={<ImportListPage />} />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="product-skus" />
            }
          >
            <Route
              path="/products/:productId/skus"
              element={<ProductSkusRoute />}
            />
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
