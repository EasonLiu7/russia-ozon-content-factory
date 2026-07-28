import { useQueryClient } from "@tanstack/react-query";
import { Alert } from "antd";
import type { PropsWithChildren } from "react";
import { Outlet, useParams } from "react-router-dom";

import type { AuthenticatedUser } from "@/features/auth/types";

import { sessionQueryKey } from "./queryClient";

type RequireCapabilityProps = PropsWithChildren<{
  navigationItemId: string;
}>;

const ROUTE_CAPABILITY_REQUIREMENTS: Readonly<
  Record<string, readonly string[]>
> = {
  imports: ["import:create"],
  "product-skus": ["product:read", "sku:configure"],
  "accounts-and-permissions": ["member:manage"],
};

export function RequireCapability({
  children,
  navigationItemId,
}: RequireCapabilityProps) {
  const queryClient = useQueryClient();
  const session = queryClient.getQueryData<AuthenticatedUser>(sessionQueryKey);
  const { organizationSlug } = useParams();
  const capabilities =
    session?.organizations?.find((item) => item.slug === organizationSlug)
      ?.capabilities ?? session?.capabilities;
  const requiredCapabilities =
    ROUTE_CAPABILITY_REQUIREMENTS[navigationItemId];
  const canAccess =
    session !== undefined &&
    requiredCapabilities !== undefined &&
    requiredCapabilities.every((capability) =>
      capabilities?.includes(capability),
    );

  if (!canAccess) {
    return <Alert type="error" showIcon title="当前账号能力不足" />;
  }

  return children ?? <Outlet />;
}
