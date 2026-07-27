import { Route, Routes } from "react-router-dom";

import { LoginPage } from "@/features/auth/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";

import { RequireSession } from "./RequireSession";

function ImportsRoute() {
  return (
    <main>
      <h1>资料导入</h1>
    </main>
  );
}

function ProductSkusRoute() {
  return (
    <main>
      <h1>SKU 制作配置</h1>
    </main>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireSession />}>
        <Route path="/imports" element={<ImportsRoute />} />
        <Route path="/products/:productId/skus" element={<ProductSkusRoute />} />
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
