import { Alert, Spin } from "antd";
import { useQuery } from "@tanstack/react-query";
import type { PropsWithChildren } from "react";
import { Outlet } from "react-router-dom";

import { getCurrentUser } from "@/features/auth/api";
import { ApiError } from "@/shared/api/errors";

import { sessionQueryKey } from "./queryClient";

const URL_CONTROL_CHARACTERS = /[\u0000-\u001f\u007f]/u;

export function safeReturnTo(
  candidate: string | null | undefined,
  fallback = "/workspace/imports",
): string {
  if (
    candidate?.startsWith("/") &&
    !candidate.startsWith("//") &&
    !candidate.includes("\\") &&
    !URL_CONTROL_CHARACTERS.test(candidate)
  ) {
    return candidate;
  }
  return fallback;
}

export function RequireSession({ children }: PropsWithChildren) {
  const session = useQuery({
    queryFn: getCurrentUser,
    queryKey: sessionQueryKey,
    retry: false,
  });
  const sessionInvalid =
    session.error instanceof ApiError &&
    session.error.status === 401 &&
    session.error.code === "SESSION_INVALID";

  if (session.isPending) {
    return <Spin aria-label="正在验证会话" />;
  }

  if (session.error instanceof ApiError) {
    if (sessionInvalid) {
      return <Spin aria-label="正在返回登录页" />;
    }

    if (session.error.status === 403) {
      return <Alert type="error" showIcon title="当前账号能力不足" />;
    }
  }

  if (session.isError) {
    return <Alert type="error" showIcon title="会话校验失败，请稍后重试" />;
  }

  return children ?? <Outlet />;
}
