import { Building2, ChevronRight, Globe2, Layers3, Store } from "lucide-react";
import { useOptionalOrganization } from "@/features/organization/OrganizationProvider";

const PREVIEW_CONTEXT = {
  businessSpaceName: "俄罗斯 / Ozon",
  organizationName: "光序测试组织",
  platformCode: "OZON",
  role: "preview",
};

export function ContextBar() {
  const context = useOptionalOrganization() ?? PREVIEW_CONTEXT;
  const platformName =
    context.platformCode.toUpperCase() === "OZON"
      ? "Ozon"
      : context.platformCode;

  return (
    <div className="gx-context-bar">
      <span aria-label="组织上下文" aria-readonly="true" className="gx-context-item">
        <Building2 aria-hidden="true" size={15} />
        {context.organizationName}
      </span>
      <ChevronRight aria-hidden="true" className="gx-context-separator" size={14} />
      <span aria-label="业务空间上下文" aria-readonly="true" className="gx-context-item">
        <Store aria-hidden="true" size={15} />
        {context.businessSpaceName}
      </span>
      <ChevronRight aria-hidden="true" className="gx-context-separator" size={14} />
      <span
        aria-label="平台上下文"
        aria-readonly="true"
        className="gx-context-item gx-context-platform"
      >
        <Globe2 aria-hidden="true" size={14} />
        {platformName}
      </span>
      <span
        aria-label="更多平台（规划）"
        aria-readonly="true"
        className="gx-context-more-platforms"
        title="更多跨境电商平台将在后续阶段逐步接入"
      >
        <Layers3 aria-hidden="true" size={13} />
        更多平台
        <small>规划</small>
      </span>
      <span className="gx-context-mode">组织角色 · {context.role}</span>
    </div>
  );
}
