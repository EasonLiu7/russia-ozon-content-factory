import { Alert, Tag, Typography } from "antd";

import { NAVIGATION_CAPABILITIES } from "@/app/navigation";

const labels = {
  IMPLEMENTED: { color: "success", text: "已实现" },
  PARTIAL: { color: "warning", text: "部分实现" },
  NOT_IMPLEMENTED: { color: "default", text: "未实现" },
} as const;

export function CapabilityImplementationNotice({ capabilityId }: { capabilityId: string }) {
  const capability = NAVIGATION_CAPABILITIES.find((entry) => entry.id === capabilityId);
  if (!capability) return null;
  const state = labels[capability.implementationStatus];

  return (
    <Alert
      showIcon
      type={capability.implementationStatus === "IMPLEMENTED" ? "success" : "warning"}
      title={
        <span>
          <Tag color={state.color}>{state.text}</Tag>
          <Typography.Text strong>{capability.id}</Typography.Text>
          <Typography.Text type="secondary"> · 核心对象：{capability.primaryBusinessObject}</Typography.Text>
        </span>
      }
      description={
        capability.implementationStatus === "IMPLEMENTED"
          ? "该入口已经通过页面、API、状态机、权限和端到端完成标准。"
          : "该入口已有部分页面或领域底座，但尚未完整通过产品真源登记的页面、API、状态机、权限与端到端完成标准。"
      }
    />
  );
}
