import { Alert, Button, Card, Form, Input, Typography } from "antd";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { safeReturnTo } from "@/app/RequireSession";
import { sessionQueryKey } from "@/app/queryClient";
import { ApiError } from "@/shared/api/errors";

import { login } from "./api";
import type { LoginCredentials } from "./types";

function loginErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "AUTHENTICATION_FAILED") {
      return "账号或密码错误";
    }
    if (error.code === "LOGIN_RATE_LIMITED") {
      return "登录尝试过于频繁，请稍后重试";
    }
    if (error.code === "AUTHENTICATION_UNAVAILABLE") {
      return "认证服务暂时不可用，请稍后重试";
    }
  }
  return "登录失败，请稍后重试";
}

export function LoginPage() {
  const [form] = Form.useForm<LoginCredentials>();
  const [submitting, setSubmitting] = useState(false);
  const [loginError, setLoginError] = useState<unknown>(null);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();

  async function handleLogin(values: LoginCredentials) {
    setSubmitting(true);
    setLoginError(null);

    try {
      await login(values);
    } catch (error) {
      setLoginError(error);
      return;
    } finally {
      form.resetFields(["password"]);
      setSubmitting(false);
    }

    queryClient.removeQueries({ queryKey: sessionQueryKey });
    navigate(safeReturnTo(searchParams.get("returnTo")), { replace: true });
  }

  return (
    <main aria-labelledby="login-title">
      <Card>
        <Typography.Title id="login-title" level={1}>
          登录光序 ERP
        </Typography.Title>
        <Typography.Paragraph>当前业务空间：俄罗斯 / Ozon</Typography.Paragraph>
        {loginError ? (
          <Alert
            type="error"
            showIcon
            title={loginErrorMessage(loginError)}
          />
        ) : null}
        <Form<LoginCredentials>
          form={form}
          layout="vertical"
          onFinish={handleLogin}
        >
          <Form.Item
            label="邮箱"
            name="email"
            rules={[{ required: true, message: "请输入邮箱" }]}
          >
            <Input autoComplete="username" />
          </Form.Item>
          <Form.Item
            label="密码"
            name="password"
            rules={[{ required: true, message: "请输入密码" }]}
          >
            <Input.Password autoComplete="current-password" />
          </Form.Item>
          <Button
            aria-label="登录"
            htmlType="submit"
            loading={submitting}
            type="primary"
          >
            登录
          </Button>
        </Form>
      </Card>
    </main>
  );
}
