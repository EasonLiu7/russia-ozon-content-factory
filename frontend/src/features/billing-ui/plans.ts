export const PLAN_CATALOG_VERSION = "public-preview-2026-07";

export const PREVIEW_PLANS = [
  { code: "starter", name: "启航版", price: 299, members: 1, stores: 2, automationRuns: 2000, support: "标准支持" },
  { code: "growth", name: "增长版", price: 699, members: 5, stores: 10, automationRuns: 10000, support: "优先支持" },
  { code: "pro", name: "专业版", price: 1499, members: 15, stores: 30, automationRuns: 50000, support: "专属支持" },
] as const;
