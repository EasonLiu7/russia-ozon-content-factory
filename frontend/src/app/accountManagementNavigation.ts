import { Bell, LockKeyhole, UserRound, type LucideIcon } from "lucide-react";

import {
  resolveNavigationItems,
  type ResolvedNavigationItem,
} from "./navigation";

export type AccountManagementEntryState =
  | "IMPLEMENTED"
  | "PARTIAL"
  | "NOT_IMPLEMENTED"
  | "CONTEXTUAL"
  | "UNAVAILABLE";

export type AccountManagementEntry = {
  id: string;
  icon?: LucideIcon;
  label: string;
  route?: string;
  state: AccountManagementEntryState;
  stateLabel: "已上线" | "部分可用" | "规划中" | "从实体进入" | "无权限";
};

export type AccountManagementSection = {
  id: "account" | "organization" | "resources" | "integrations" | "security";
  label: string;
  entries: readonly AccountManagementEntry[];
};

export type AccountManagementContext = {
  capabilities: readonly string[];
  routePrefix: string;
};

const ORGANIZATION_ENTRY_IDS = [
  "system-ecosystem-140",
  "system-ecosystem-141",
  "system-ecosystem-142",
  "system-ecosystem-143",
  "system-ecosystem-144",
  "system-ecosystem-146",
] as const;

const RESOURCE_ENTRY_IDS = [
  "system-ecosystem-147",
  "system-ecosystem-148",
  "system-ecosystem-149",
  "system-ecosystem-150",
] as const;

const INTEGRATION_ENTRY_IDS = [
  "system-ecosystem-151",
  "system-ecosystem-152",
  "system-ecosystem-153",
  "system-ecosystem-154",
  "system-ecosystem-155",
  "system-ecosystem-156",
  "system-ecosystem-157",
] as const;

const SECURITY_ENTRY_IDS = [
  "system-ecosystem-158",
  "system-ecosystem-159",
  "system-ecosystem-160",
  "system-ecosystem-161",
  "system-ecosystem-162",
  "system-ecosystem-163",
  "system-ecosystem-164",
] as const;

const ACCOUNT_ENTRIES: readonly AccountManagementEntry[] = [
  { id: "account-profile", icon: UserRound, label: "个人资料", state: "NOT_IMPLEMENTED", stateLabel: "规划中" },
  { id: "account-security", icon: LockKeyhole, label: "账号安全", state: "NOT_IMPLEMENTED", stateLabel: "规划中" },
  { id: "account-notifications", icon: Bell, label: "通知偏好", state: "NOT_IMPLEMENTED", stateLabel: "规划中" },
];

function toManagementEntry(item: ResolvedNavigationItem): AccountManagementEntry {
  if (item.implementationStatus === "NOT_IMPLEMENTED") {
    return {
      id: item.id,
      icon: item.icon,
      label: item.label,
      route: item.route,
      state: "NOT_IMPLEMENTED",
      stateLabel: "规划中",
    };
  }
  if (item.disabledReason === "当前账号能力不足") {
    return {
      id: item.id,
      icon: item.icon,
      label: item.label,
      route: undefined,
      state: "UNAVAILABLE",
      stateLabel: "无权限",
    };
  }
  if (item.availability === "CONTEXTUAL") {
    return {
      id: item.id,
      icon: item.icon,
      label: item.label,
      route: undefined,
      state: "CONTEXTUAL",
      stateLabel: "从实体进入",
    };
  }
  if (item.implementationStatus === "PARTIAL") {
    return {
      id: item.id,
      icon: item.icon,
      label: item.label,
      route: item.route,
      state: "PARTIAL",
      stateLabel: "部分可用",
    };
  }
  return {
    id: item.id,
    icon: item.icon,
    label: item.label,
    route: item.route,
    state: "IMPLEMENTED",
    stateLabel: "已上线",
  };
}

function entriesById(
  ids: readonly string[],
  items: ReadonlyMap<string, ResolvedNavigationItem>,
): AccountManagementEntry[] {
  return ids.map((id) => {
    const item = items.get(id);
    if (!item) throw new Error(`管理能力 ${id} 未登记`);
    return toManagementEntry(item);
  });
}

export function resolveAccountManagementSections(
  context: AccountManagementContext,
): AccountManagementSection[] {
  const items = new Map(
    resolveNavigationItems(context)
      .flatMap((group) => group.items)
      .map((item) => [item.id, item] as const),
  );

  return [
    { id: "account", label: "当前账号", entries: ACCOUNT_ENTRIES },
    {
      id: "organization",
      label: "组织与权限",
      entries: entriesById(ORGANIZATION_ENTRY_IDS, items),
    },
    {
      id: "resources",
      label: "订阅与资源",
      entries: entriesById(RESOURCE_ENTRY_IDS, items),
    },
    {
      id: "integrations",
      label: "集成与开放",
      entries: entriesById(INTEGRATION_ENTRY_IDS, items),
    },
    {
      id: "security",
      label: "安全、数据与支持",
      entries: entriesById(SECURITY_ENTRY_IDS, items),
    },
  ];
}
