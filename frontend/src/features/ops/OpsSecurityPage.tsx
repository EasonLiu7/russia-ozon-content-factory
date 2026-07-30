import { Alert, Button, Card, Form, Input, Typography } from "antd";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { changePassword } from "@/features/auth/api";
import { ApiError } from "@/shared/api/errors";

type PasswordForm = {
  currentPassword: string;
  newPassword: string;
  confirmation: string;
};

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "CURRENT_PASSWORD_INVALID") {
      return "当前密码不正确";
    }
    if (error.code === "PASSWORD_POLICY_INVALID") {
      return "新密码必须为 12 至 128 位可打印字符";
    }
  }
  return "密码修改失败，请稍后重试";
}

export function OpsSecurityPage() {
  const [form] = Form.useForm<PasswordForm>();
  const queryClient = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const [changed, setChanged] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function submit(values: PasswordForm) {
    setError(null);
    setChanged(false);
    if (values.newPassword !== values.confirmation) {
      setError(new Error("PASSWORD_CONFIRMATION_MISMATCH"));
      return;
    }
    setSubmitting(true);
    try {
      await changePassword({
        current_password: values.currentPassword,
        new_password: values.newPassword,
      });
      queryClient.clear();
      form.resetFields();
      setChanged(true);
    } catch (caught) {
      setError(caught);
      form.resetFields(["currentPassword", "newPassword", "confirmation"]);
    } finally {
      setSubmitting(false);
    }
  }

  const confirmationMismatch =
    error instanceof Error && error.message === "PASSWORD_CONFIRMATION_MISMATCH";

  return (
    <section className="gx-ops-page" aria-labelledby="ops-security-title">
      <div className="gx-ops-page__heading">
        <div>
          <Typography.Text className="gx-ops-eyebrow">
            ACCOUNT SECURITY
          </Typography.Text>
          <Typography.Title id="ops-security-title" level={1}>
            账号与安全
          </Typography.Title>
          <Typography.Paragraph>
            修改后全部旧会话立即失效，不会在页面、日志或审计中保存密码。
          </Typography.Paragraph>
        </div>
      </div>
      <Card className="gx-ops-security-card">
        {changed ? (
          <Alert
            type="success"
            showIcon
            title="密码已修改，请使用新密码重新登录"
            action={<Link to="/login">返回登录</Link>}
          />
        ) : null}
        {error ? (
          <Alert
            type="error"
            showIcon
            title={
              confirmationMismatch
                ? "两次输入的新密码不一致"
                : errorMessage(error)
            }
          />
        ) : null}
        <Form<PasswordForm> form={form} layout="vertical" onFinish={submit}>
          <Form.Item
            label="当前密码"
            name="currentPassword"
            rules={[{ required: true, message: "请输入当前密码" }]}
          >
            <Input.Password autoComplete="current-password" />
          </Form.Item>
          <Form.Item
            label="新密码"
            name="newPassword"
            rules={[
              { required: true, message: "请输入新密码" },
              { min: 12, message: "新密码至少 12 位" },
            ]}
          >
            <Input.Password autoComplete="new-password" />
          </Form.Item>
          <Form.Item
            label="确认新密码"
            name="confirmation"
            rules={[{ required: true, message: "请再次输入新密码" }]}
          >
            <Input.Password autoComplete="new-password" />
          </Form.Item>
          <Button htmlType="submit" loading={submitting} type="primary">
            修改密码
          </Button>
        </Form>
      </Card>
    </section>
  );
}
