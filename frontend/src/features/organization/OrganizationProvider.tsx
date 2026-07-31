import { Alert, Spin } from "antd";
import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type PropsWithChildren,
} from "react";
import { Navigate, useLocation, useParams } from "react-router";

import { sessionQueryKey } from "@/app/queryClient";
import type { AuthenticatedUser } from "@/features/auth/types";
import { apiClient } from "@/shared/api/client";

export type OrganizationContextValue = {
  businessSpaceId: string;
  businessSpaceName: string;
  organizationId: string;
  organizationName: string;
  organizationSlug: string;
  platformCode: string;
  workspaceSlug: string;
  role: string;
  capabilities: string[];
  path: (suffix: string) => string;
};

const OrganizationContext = createContext<OrganizationContextValue | null>(
  null,
);

export function OrganizationProvider({ children }: PropsWithChildren) {
  const { organizationSlug = "", workspaceSlug = "" } = useParams();
  const location = useLocation();
  const queryClient = useQueryClient();
  const session = queryClient.getQueryData<AuthenticatedUser>(sessionQueryKey);
  const [readyKey, setReadyKey] = useState("");

  const context = useMemo<OrganizationContextValue | null>(() => {
    const organization = session?.organizations?.find(
      (candidate) => candidate.slug === organizationSlug,
    );
    const workspace = organization?.business_spaces.find(
      (candidate) => candidate.slug === workspaceSlug,
    );
    if (!organization || !workspace) {
      return null;
    }
    const prefix = `/o/${encodeURIComponent(
      organization.slug,
    )}/w/${encodeURIComponent(workspace.slug)}`;
    return {
      businessSpaceId: workspace.id,
      businessSpaceName: workspace.name,
      capabilities: organization.capabilities,
      organizationId: organization.id,
      organizationName: organization.name,
      organizationSlug: organization.slug,
      path: (suffix) =>
        suffix.length === 0
          ? prefix
          : `${prefix}${suffix.startsWith("/") ? suffix : `/${suffix}`}`,
      platformCode: workspace.platform_code,
      role: organization.role,
      workspaceSlug: workspace.slug,
    };
  }, [organizationSlug, session, workspaceSlug]);

  const contextKey = context
    ? `${context.organizationId}:${context.businessSpaceId}`
    : "";
  const fallbackOrganization =
    session?.organizations?.find(
      (candidate) =>
        candidate.id === session.default_organization_id &&
        candidate.business_spaces.length > 0,
    ) ??
    session?.organizations?.find(
      (candidate) => candidate.business_spaces.length > 0,
    );
  const fallbackWorkspace = fallbackOrganization?.business_spaces[0];

  useEffect(() => {
    let active = true;
    setReadyKey("");
    apiClient.setTenantContext(undefined);
    if (!context) {
      return;
    }
    void queryClient.cancelQueries().then(() => {
      if (!active) {
        return;
      }
      queryClient.removeQueries({
        predicate: (query) => query.queryKey[0] !== sessionQueryKey[0],
      });
      apiClient.setTenantContext(context);
      setReadyKey(contextKey);
    });
    return () => {
      active = false;
      apiClient.setTenantContext(undefined);
    };
  }, [context, contextKey, queryClient]);

  if (!context) {
    if (fallbackOrganization && fallbackWorkspace) {
      const suffix = location.pathname.replace(
        /^\/o\/[^/]+\/w\/[^/]+/,
        "",
      );
      const fallbackPath = `/o/${encodeURIComponent(
        fallbackOrganization.slug,
      )}/w/${encodeURIComponent(fallbackWorkspace.slug)}${suffix}`;
      return (
        <Navigate
          replace
          to={`${fallbackPath}${location.search}${location.hash}`}
        />
      );
    }
    return <Alert type="error" showIcon title="组织或业务空间不存在" />;
  }
  if (readyKey !== contextKey) {
    return <Spin aria-label="正在加载组织上下文" />;
  }
  return (
    <OrganizationContext.Provider value={context}>
      {children}
    </OrganizationContext.Provider>
  );
}

export function useOrganization(): OrganizationContextValue {
  const context = useContext(OrganizationContext);
  if (!context) {
    throw new Error("OrganizationProvider is required");
  }
  return context;
}

export function useOptionalOrganization(): OrganizationContextValue | null {
  return useContext(OrganizationContext);
}
