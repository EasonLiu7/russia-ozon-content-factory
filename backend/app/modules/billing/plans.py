from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PlanDefinition:
    code: str
    name: str
    monthly_price_cny: int
    included_members: int
    included_stores: int
    included_automation_runs: int
    support_level: str


PLAN_CATALOG_VERSION = "public-preview-2026-07"
PLAN_CATALOG = (
    PlanDefinition("starter", "启航版", 299, 1, 2, 2_000, "标准支持"),
    PlanDefinition("growth", "增长版", 699, 5, 10, 10_000, "优先支持"),
    PlanDefinition("pro", "专业版", 1_499, 15, 30, 50_000, "专属支持"),
)
