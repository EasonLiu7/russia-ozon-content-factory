import { useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";

import type { AuthenticatedUser } from "@/features/auth/types";
import { NotFoundPage } from "@/pages/NotFoundPage";

import { AppShell } from "./AppShell";
import { IMPORTS_ROUTE } from "./navigation";
import { sessionQueryKey } from "./queryClient";
import { RequireCapability } from "./RequireCapability";
import { RequireSession } from "./RequireSession";

const LoginPage = lazy(async () => {
  const module = await import("@/features/auth/LoginPage");
  return { default: module.LoginPage };
});

const ImportListPage = lazy(async () => {
  const module = await import("@/features/imports/ImportListPage");
  return { default: module.ImportListPage };
});

const ProductSkusPage = lazy(async () => {
  const module = await import("@/features/production/ProductSkusPage");
  return { default: module.ProductSkusPage };
});

function LazyRoute({
  children,
  label,
}: {
  children: ReactNode;
  label: string;
}) {
  return (
    <Suspense fallback={<p role="status">{label}</p>}>
      {children}
    </Suspense>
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
      <Route path="/" element={<Navigate to={IMPORTS_ROUTE} replace />} />
      <Route
        path="/login"
        element={
          <LazyRoute label="正在加载登录页面…">
            <LoginPage />
          </LazyRoute>
        }
      />
      <Route element={<RequireSession />}>
        <Route element={<ProtectedAppShell />}>
          <Route element={<RequireCapability navigationItemId="imports" />}>
            <Route
              path={IMPORTS_ROUTE}
              element={
                <LazyRoute label="正在加载导入任务…">
                  <ImportListPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="product-skus" />
            }
          >
            <Route
              path="/products/:productId/skus"
              element={
                <LazyRoute label="正在加载 SKU 制作配置…">
                  <ProductSkusPage />
                </LazyRoute>
              }
            />
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
