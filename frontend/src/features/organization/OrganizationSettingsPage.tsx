import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useOrganization } from "./OrganizationProvider";
import {
  createInvitation,
  freezeMember,
  listInvitations,
  listMembers,
  revokeInvitation,
} from "./api";

const memberKey = ["organization", "members"] as const;
const invitationKey = ["organization", "invitations"] as const;

export function OrganizationSettingsPage() {
  const organization = useOrganization();
  const queryClient = useQueryClient();
  const [oneTimeToken, setOneTimeToken] = useState<string>();
  const members = useQuery({ queryFn: listMembers, queryKey: memberKey });
  const invitations = useQuery({
    queryFn: listInvitations,
    queryKey: invitationKey,
  });
  const invite = useMutation({
    mutationFn: createInvitation,
    onSuccess: async (result) => {
      setOneTimeToken(result.invitation_token);
      await queryClient.invalidateQueries({ queryKey: invitationKey });
    },
  });
  const freeze = useMutation({
    mutationFn: freezeMember,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: memberKey });
    },
  });
  const revoke = useMutation({
    mutationFn: revokeInvitation,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: invitationKey });
    },
  });

  return (
    <main aria-labelledby="organization-settings-title">
      <Typography.Title id="organization-settings-title" level={2}>
        组织账号与权限
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        管理 {organization.organizationName} 的业务成员和邀请。系统级角色不在此处授权。
      </Typography.Paragraph>
      {oneTimeToken ? (
        <Alert
          closable
          description={oneTimeToken}
          message="一次性邀请令牌，请通过安全渠道发送；关闭后不再显示"
          onClose={() => setOneTimeToken(undefined)}
          showIcon
          type="warning"
        />
      ) : null}
      <Card title="邀请成员">
        <Form
          layout="inline"
          onFinish={(values: { email: string; role: string }) =>
            invite.mutate(values)
          }
        >
          <Form.Item
            name="email"
            rules={[{ required: true, type: "email" }]}
          >
            <Input aria-label="成员邮箱" placeholder="member@example.com" />
          </Form.Item>
          <Form.Item initialValue="operator" name="role">
            <Select
              aria-label="组织角色"
              options={[
                { label: "管理员", value: "admin" },
                { label: "运营", value: "operator" },
                { label: "审核", value: "reviewer" },
                { label: "发布", value: "publisher" },
                { label: "只读", value: "viewer" },
              ]}
              style={{ width: 140 }}
            />
          </Form.Item>
          <Button htmlType="submit" loading={invite.isPending} type="primary">
            创建邀请
          </Button>
        </Form>
      </Card>
      <Card title="成员" style={{ marginTop: 16 }}>
        <Table
          dataSource={members.data ?? []}
          loading={members.isPending}
          pagination={false}
          rowKey="account_id"
          columns={[
            { dataIndex: "email", title: "邮箱" },
            { dataIndex: "role", title: "角色" },
            {
              dataIndex: "status",
              title: "状态",
              render: (value: string) => (
                <Tag color={value === "active" ? "green" : "default"}>
                  {value}
                </Tag>
              ),
            },
            {
              title: "操作",
              render: (_, record) => (
                <Button
                  danger
                  disabled={
                    record.role === "owner" || record.status === "frozen"
                  }
                  loading={freeze.isPending}
                  onClick={() => freeze.mutate(record.account_id)}
                  size="small"
                >
                  停用
                </Button>
              ),
            },
          ]}
        />
      </Card>
      <Card title="待处理邀请" style={{ marginTop: 16 }}>
        <Space direction="vertical" style={{ width: "100%" }}>
          {(invitations.data ?? []).map((item) => (
            <Card key={item.id} size="small">
              <Space>
                <span>{item.email}</span>
                <Tag>{item.role}</Tag>
                <Tag>{item.status}</Tag>
                <Button
                  danger
                  disabled={item.status !== "pending"}
                  onClick={() => revoke.mutate(item.id)}
                  size="small"
                >
                  撤销
                </Button>
              </Space>
            </Card>
          ))}
        </Space>
      </Card>
    </main>
  );
}
