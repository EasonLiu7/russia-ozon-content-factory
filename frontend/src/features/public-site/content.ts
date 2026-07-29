import {
  Bot,
  Boxes,
  ChartNoAxesCombined,
  Network,
  type LucideIcon,
} from "lucide-react";

export type PublicCapability = {
  description: string;
  icon: LucideIcon;
  title: string;
};

export const PUBLIC_CAPABILITIES: readonly PublicCapability[] = [
  {
    description:
      "连接 1688 等货源，把商品、变体、属性与原始素材沉淀为可追溯的供应链资料。",
    icon: Network,
    title: "采集与供应链",
  },
  {
    description:
      "围绕事实证据组织商品资料，用 AI 辅助生成图片、文案、翻译与平台属性。",
    icon: Boxes,
    title: "商品与智能内容",
  },
  {
    description:
      "把同一份商品资料安全映射到多个跨境平台和店铺，并统一管理刊登结果。",
    icon: Bot,
    title: "多平台刊登与运营",
  },
  {
    description:
      "用可审计的工作流承接重复操作，让异常、成本、用量和经营结果保持可见。",
    icon: ChartNoAxesCombined,
    title: "自动化与经营洞察",
  },
] as const;

export const PUBLIC_NAVIGATION = [
  { label: "产品能力", to: "/features" },
  { label: "路线图", to: "/roadmap" },
  { label: "隐私政策", to: "/privacy" },
  { label: "服务条款", to: "/terms" },
] as const;
