import {
  resolveNavigationItems,
  type ResolvedNavigationItem,
} from "./navigation";

export type AccountManagementEntryState =
  | "PARTIAL"
  | "NOT_IMPLEMENTED"
  | "UNAVAILABLE";

export type AccountManagementEntry = {
  id: string;
  label: string;
  route?: string;
  state: AccountManagementEntryState;
  stateLabel: "部分实现" | "未实现" | "无权限";
};

export type AccountManagementSection = {
  id: "account" | "organization" | "resources";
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
] as const;

const RESOURCE_ENTRY_IDS = [
  "system-ecosystem-147",
  "system-ecosystem-148",
  "system-ecosystem-149",
  "system-ecosystem-150",
] as const;

const ACCOUNT_ENTRIES: readonly AccountManagementEntry[] = [
  {
    id: "account-profile",
    label: "个人资料",
    state: "NOT_IMPLEMENTED",
    stateLabel: "未实现",
  },
  {
    id: "account-security",
    label: "账号安全",
    state: "NOT_IMPLEMENTED",
    stateLabel: "未实现",
  },
  {
    id: "account-notifications",
    label: "通知偏好",
    state: "NOT_IMPLEMENTED",
    stateLabel: "未实现",
  },
];

function toManagementEntry(
  item: ResolvedNavigationItem,
): AccountManagementEntry {
  if (item.disabled) {
    return {
      id: item.id,
      label: item.label,
      route: undefined,
      state: "UNAVAILABLE",
      stateLabel: "无权限",
    };
  }
  if (item.implementationStatus === "NOT_IMPLEMENTED") {
    return {
      id: item.id,
      label: item.label,
      route: item.route,
      state: "NOT_IMPLEMENTED",
      stateLabel: "未实现",
    };
  }
  return {
    id: item.id,
    label: item.label,
    route: item.route,
    state: "PARTIAL",
    stateLabel: "部分实现",
  };
}

function entriesById(
  ids: readonly string[],
  items: ReadonlyMap<string, ResolvedNavigationItem>,
): AccountManagementEntry[] {
  return ids.map((id) => {
    const item = items.get(id);
    if (!item) {
      throw new Error(`管理能力 ${id} 未登记`);
    }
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
    {
      id: "account",
      label: "当前账号",
      entries: ACCOUNT_ENTRIES,
    },
    {
      id: "organization",
      label: "当前组织",
      entries: entriesById(ORGANIZATION_ENTRY_IDS, items),
    },
    {
      id: "resources",
      label: "订阅与资源",
      entries: entriesById(RESOURCE_ENTRY_IDS, items),
    },
  ];
}
