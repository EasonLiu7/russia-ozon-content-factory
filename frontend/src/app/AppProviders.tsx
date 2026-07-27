import { StyleProvider } from "@ant-design/cssinjs";
import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { useEffect, type PropsWithChildren } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { apiClient } from "@/shared/api/client";

import { safeReturnTo } from "./RequireSession";

type AppProvidersProps = PropsWithChildren<{
  queryClient: QueryClient;
}>;

export function AppProviders({ children, queryClient }: AppProvidersProps) {
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    let handled = false;
    const unregister = apiClient.registerSessionInvalidHandler(() => {
      if (handled || location.pathname === "/login") {
        return;
      }

      handled = true;
      const currentPath = `${location.pathname}${location.search}${location.hash}`;
      const search = new URLSearchParams({ returnTo: safeReturnTo(currentPath) });
      queryClient.clear();
      navigate(`/login?${search.toString()}`, { replace: true });
    });

    return unregister;
  }, [
    location.hash,
    location.pathname,
    location.search,
    navigate,
    queryClient,
  ]);

  return (
    <QueryClientProvider client={queryClient}>
      <StyleProvider>{children}</StyleProvider>
    </QueryClientProvider>
  );
}
