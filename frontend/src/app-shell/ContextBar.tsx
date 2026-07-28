import { Building2, ChevronRight, Store } from "lucide-react";

export type OrganizationContext = {
  businessSpaceId: string;
  businessSpaceName: string;
  organizationId: string;
  organizationName: string;
  platformCode: string;
  storeId?: string;
};

export const PREVIEW_ORGANIZATION_CONTEXT: OrganizationContext = {
  businessSpaceId: "preview-ozon-ru",
  businessSpaceName: "俄罗斯 / Ozon",
  organizationId: "preview-guangxu",
  organizationName: "光序测试组织",
  platformCode: "OZON",
};

export function ContextBar({
  context = PREVIEW_ORGANIZATION_CONTEXT,
}: {
  context?: OrganizationContext;
}) {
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
      <span className="gx-context-mode">预览数据 · 只读上下文</span>
    </div>
  );
}
