import {
  CAPABILITY_CATALOG,
  type CapabilityCatalogEntry,
  type CapabilityImplementationStatus,
  type CapabilityStatus,
} from "./capabilityCatalog";
import {
  NAVIGATION_AREAS,
  navigationAreaForCapability,
  navigationTierForCapability,
  type NavigationAreaId,
  type NavigationTier,
} from "./navigationPresentation";
import { resultSidebarDomainForCapability } from "./resultSidebarNavigation";
import { officialWebsiteRouteSuffix } from "./officialWebsiteRoute";

export { officialWebsiteRouteSuffix } from "./officialWebsiteRoute";

export type OfficialWebsiteEntryProjection = {
  capabilityId: string;
  label: string;
  areaId: NavigationAreaId;
  areaLabel: string;
  navigationTier: NavigationTier;
  entryLayerLabel: "主入口" | "进阶工具" | "规划功能" | "账户与组织管理";
  availability: CapabilityStatus;
  availabilityLabel: "已开放" | "从实体进入" | "规划中";
  implementationStatus: CapabilityImplementationStatus;
  implementationStatusLabel: "已实现" | "部分实现" | "未实现";
  professionalGroupLabel: string;
  routeSuffix: string | null;
  workspacePathTemplate: string | null;
};

const AREA_LABELS = new Map<string, string>([
  ...NAVIGATION_AREAS.map(({ id, label }) => [id, label] as const),
  ["management", "账户与组织管理"],
]);

function availabilityLabel(
  status: CapabilityStatus,
): OfficialWebsiteEntryProjection["availabilityLabel"] {
  if (status === "AVAILABLE") return "已开放";
  if (status === "CONTEXTUAL") return "从实体进入";
  return "规划中";
}

function implementationStatusLabel(
  status: CapabilityImplementationStatus,
): OfficialWebsiteEntryProjection["implementationStatusLabel"] {
  if (status === "IMPLEMENTED") return "已实现";
  if (status === "PARTIAL") return "部分实现";
  return "未实现";
}

function entryLayerLabel(
  capability: CapabilityCatalogEntry,
  tier: NavigationTier,
): OfficialWebsiteEntryProjection["entryLayerLabel"] {
  if (tier === "MANAGEMENT") return "账户与组织管理";
  if (
    capability.status === "PLANNED" ||
    capability.implementationStatus === "NOT_IMPLEMENTED"
  ) {
    return "规划功能";
  }
  return tier === "ADVANCED" ? "进阶工具" : "主入口";
}

function projectCapability(
  capability: CapabilityCatalogEntry,
): OfficialWebsiteEntryProjection {
  const areaId =
    resultSidebarDomainForCapability(capability.id) ??
    navigationAreaForCapability(capability.id);
  const navigationTier = navigationTierForCapability(capability.id);
  if (!areaId || !navigationTier) {
    throw new Error(`官网入口 ${capability.id} 缺少六域展示合同`);
  }
  const areaLabel = AREA_LABELS.get(areaId);
  if (!areaLabel) throw new Error(`官网入口 ${capability.id} 缺少业务域名称`);
  const routeSuffix = officialWebsiteRouteSuffix(capability);

  return {
    capabilityId: capability.id,
    label: capability.label,
    areaId,
    areaLabel,
    navigationTier,
    entryLayerLabel: entryLayerLabel(capability, navigationTier),
    availability: capability.status,
    availabilityLabel: availabilityLabel(capability.status),
    implementationStatus: capability.implementationStatus,
    implementationStatusLabel: implementationStatusLabel(
      capability.implementationStatus,
    ),
    professionalGroupLabel: capability.groupLabel,
    routeSuffix,
    workspacePathTemplate: routeSuffix
      ? `/o/:organizationSlug/w/:workspaceSlug${routeSuffix}`
      : null,
  };
}

export const OFFICIAL_WEBSITE_ENTRIES: readonly OfficialWebsiteEntryProjection[] =
  CAPABILITY_CATALOG.map(projectCapability);

const OFFICIAL_WEBSITE_ENTRY_BY_ID = new Map(
  OFFICIAL_WEBSITE_ENTRIES.map((entry) => [entry.capabilityId, entry] as const),
);

export function officialWebsiteEntryById(
  capabilityId: string,
): OfficialWebsiteEntryProjection | undefined {
  return OFFICIAL_WEBSITE_ENTRY_BY_ID.get(capabilityId);
}
