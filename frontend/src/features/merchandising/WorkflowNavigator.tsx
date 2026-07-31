import { Card, Steps } from "antd";
import { useNavigate, useParams, useSearchParams } from "react-router";

export type WorkflowStage =
  | "SOURCING"
  | "PRODUCT"
  | "MAPPING"
  | "CONTENT"
  | "PRICING"
  | "READINESS"
  | "DRY_RUN";

const stages: Array<{ key: WorkflowStage; title: string; path: string }> = [
  { key: "SOURCING", title: "货源采集", path: "sourcing/intake" },
  { key: "PRODUCT", title: "商品主数据", path: "products/intake" },
  { key: "MAPPING", title: "类目属性", path: "products/mappings" },
  { key: "CONTENT", title: "内容与 AI", path: "content/drafts" },
  { key: "PRICING", title: "定价门禁", path: "pricing/simulator" },
  { key: "READINESS", title: "刊登准备", path: "publication/readiness" },
  { key: "DRY_RUN", title: "Dry-run", path: "publication/dry-run" },
];

export function WorkflowNavigator({ current }: { current: WorkflowStage }) {
  const navigate = useNavigate();
  const { organizationSlug, businessSpaceSlug } = useParams();
  const [search] = useSearchParams();
  const currentIndex = stages.findIndex((stage) => stage.key === current);
  return (
    <Card size="small" title="P1-S02 商品生产闭环" styles={{ body: { padding: "14px 18px 10px" } }}>
      <Steps
        current={currentIndex}
        responsive
        size="small"
        items={stages.map((stage) => ({ title: stage.title }))}
        onChange={(index) => {
          const stage = stages[index];
          const query = search.toString();
          navigate(`/o/${organizationSlug}/w/${businessSpaceSlug}/${stage.path}${query ? `?${query}` : ""}`);
        }}
      />
    </Card>
  );
}
