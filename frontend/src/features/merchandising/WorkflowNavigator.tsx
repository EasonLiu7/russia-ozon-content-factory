import { Alert, Card, Steps } from "antd";
import { useNavigate, useParams, useSearchParams } from "react-router";

import { cn } from "@/shared/lib/cn";

export type WorkflowStage =
  | "DISCOVERY"
  | "CLAIM"
  | "EDIT"
  | "PUBLISH"
  | "SOURCING"
  | "PRODUCT"
  | "MAPPING"
  | "CONTENT"
  | "PRICING"
  | "READINESS"
  | "DRY_RUN";

type ProductFlowOrigin = "link" | "selection";

function activeIndex(stage: WorkflowStage) {
  if (stage === "DISCOVERY" || stage === "SOURCING") return 0;
  if (stage === "CLAIM" || stage === "PRODUCT") return 1;
  if (["EDIT", "MAPPING", "CONTENT", "PRICING"].includes(stage)) return 2;
  return 3;
}

export function WorkflowNavigator({
  current,
  origin = "link",
  sticky = false,
}: {
  current: WorkflowStage;
  origin?: ProductFlowOrigin;
  sticky?: boolean;
}) {
  const navigate = useNavigate();
  const { organizationSlug, workspaceSlug, businessSpaceSlug } = useParams();
  const [search] = useSearchParams();
  const resolvedWorkspaceSlug = workspaceSlug ?? businessSpaceSlug;
  const resolvedOrigin = (search.get("origin") === "selection" ? "selection" : origin) as ProductFlowOrigin;
  const productId = search.get("productId");
  const sourceProductId = search.get("sourceProductId");
  const snapshotId = search.get("snapshotId");
  const selectionResultId = search.get("selectionResultId");
  const stages = [
    { title: resolvedOrigin === "selection" ? "选品" : "采集", content: resolvedOrigin === "selection" ? "项目与结果池" : "链接与来源快照" },
    { title: "认领", content: "确认商品身份" },
    { title: "智能编辑", content: "自动生产 + 人工修订" },
    { title: "发布", content: "冻结与零写入预检" },
  ];

  const navigateStage = (index: number) => {
    const base = `/o/${organizationSlug}/w/${resolvedWorkspaceSlug}`;
    const params = new URLSearchParams();
    params.set("origin", resolvedOrigin);
    if (index === 0) {
      navigate(`${base}/${resolvedOrigin === "selection" ? "selection/projects" : "sourcing/intake"}`);
      return;
    }
    if (index === 1) {
      if (sourceProductId) params.set("sourceProductId", sourceProductId);
      if (snapshotId) params.set("snapshotId", snapshotId);
      if (selectionResultId) params.set("selectionResultId", selectionResultId);
      navigate(`${base}/products/intake?${params.toString()}`);
      return;
    }
    if (productId) params.set("productId", productId);
    params.set("panel", index === 3 ? "package" : "overview");
    navigate(`${base}/products/master?${params.toString()}`);
  };

  return (
    <nav
      aria-label="商品生产流程"
      className={cn(
        "gx-workflow-navigator",
        sticky && "gx-workflow-navigator--sticky",
      )}
    >
      <Card size="small" title="商品生产主流程" styles={{ body: { padding: "14px 18px 12px" } }}>
        <Steps
          current={activeIndex(current)}
          responsive
          size="small"
          items={stages}
          onChange={navigateStage}
        />
        <Alert
          style={{ marginTop: 12 }}
          type="info"
          showIcon
          title="类目、内容、图片、定价等专业能力已收进智能编辑器"
          description="导航中的进阶入口继续用于规则配置、批量处理和异常恢复，不再要求用户逐页跳转。发布阶段当前只开放商品包冻结和零写入预检。"
        />
      </Card>
    </nav>
  );
}
