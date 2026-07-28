import { Building2, ChevronRight, Store } from "lucide-react";
import { useOptionalOrganization } from "@/features/organization/OrganizationProvider";

const PREVIEW_CONTEXT = {
  businessSpaceName: "俄罗斯 / Ozon",
  organizationName: "光序测试组织",
  platformCode: "OZON",
  role: "preview",
};

export function ContextBar() {
  const context = useOptionalOrganization() ?? PREVIEW_CONTEXT;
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
      <span className="gx-context-platform">{context.platformCode}</span>
      <span className="gx-context-mode">组织角色 · {context.role}</span>
    </div>
  );
}
