import { Card, Tag, Typography } from "antd";
import { Activity, Database, LockKeyhole, Server } from "lucide-react";

import { tryReadBuildInfo } from "@/shared/buildInfo";

const operationalAreas = [
  {
    icon: Server,
    title: "应用与发布",
    description: "查看当前固定版本、发布渠道与后续部署入口。",
    state: "当前版本可见",
  },
  {
    icon: Database,
    title: "数据与任务",
    description: "数据库、队列、对象存储和后台任务监控将在此汇总。",
    state: "持续建设",
  },
  {
    icon: LockKeyhole,
    title: "安全与审计",
    description: "管理 OPS 身份、密码和关键运维操作的审计边界。",
    state: "账号安全已启用",
  },
] as const;

export function OpsDashboardPage() {
  const build = tryReadBuildInfo();

  return (
    <section className="gx-ops-page" aria-labelledby="ops-dashboard-title">
      <div className="gx-ops-page__heading">
        <div>
          <Typography.Text className="gx-ops-eyebrow">
            <Activity aria-hidden="true" size={16} />
            INTERNAL CONTROL PLANE
          </Typography.Text>
          <Typography.Title id="ops-dashboard-title" level={1}>
            OPS 运行控制台
          </Typography.Title>
          <Typography.Paragraph>
            光序 ERP 的内部运行、发布、安全与资源管理入口。
          </Typography.Paragraph>
        </div>
        <Tag color="success">受保护的内部入口</Tag>
      </div>

      <Card className="gx-ops-build-card">
        <span>当前运行身份</span>
        <strong>{build ? `${build.channel} · v${build.version}` : "本地开发环境"}</strong>
        <code>{build?.gitSha ?? "development"}</code>
      </Card>

      <div className="gx-ops-grid">
        {operationalAreas.map(({ description, icon: Icon, state, title }) => (
          <Card key={title}>
            <Icon aria-hidden="true" size={21} />
            <Typography.Title level={2}>{title}</Typography.Title>
            <Typography.Paragraph>{description}</Typography.Paragraph>
            <Tag>{state}</Tag>
          </Card>
        ))}
      </div>
    </section>
  );
}
