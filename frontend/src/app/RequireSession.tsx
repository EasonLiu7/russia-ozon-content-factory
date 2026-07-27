import { Alert, Spin } from "antd";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type PropsWithChildren } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";

import { getCurrentUser } from "@/features/auth/api";
import { ApiError } from "@/shared/api/errors";

import { sessionQueryKey } from "./queryClient";

const URL_CONTROL_CHARACTERS = /[\u0000-\u001f\u007f]/u;

export function safeReturnTo(candidate: string | null | undefined): string {
  if (
    candidate?.startsWith("/") &&
    !candidate.startsWith("//") &&
    !candidate.includes("\\") &&
    !URL_CONTROL_CHARACTERS.test(candidate)
  ) {
    return candidate;
  }
  return "/imports";
}

export function RequireSession({ children }: PropsWithChildren) {
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [redirecting, setRedirecting] = useState(false);
  const session = useQuery({
    enabled: !redirecting,
    queryFn: getCurrentUser,
    queryKey: sessionQueryKey,
    retry: false,
  });
  const sessionInvalid =
    session.error instanceof ApiError &&
    session.error.status === 401 &&
    session.error.code === "SESSION_INVALID";
  const returnTo = `${location.pathname}${location.search}${location.hash}`;

  useEffect(() => {
    if (sessionInvalid) {
      setRedirecting(true);
    }
  }, [sessionInvalid]);

  useEffect(() => {
    if (!redirecting) {
      return;
    }
    queryClient.clear();
    const search = new URLSearchParams({ returnTo: safeReturnTo(returnTo) });
    navigate(`/login?${search.toString()}`, { replace: true });
  }, [navigate, queryClient, redirecting, returnTo]);

  if (redirecting) {
    return <Spin aria-label="正在返回登录页" />;
  }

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
