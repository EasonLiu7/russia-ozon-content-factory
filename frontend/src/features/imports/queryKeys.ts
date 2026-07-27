export const importQueryKeys = {
  all: ["imports"] as const,
  lists: () => ["imports", "list"] as const,
  list: (status: string | null, cursor: string | null) =>
    ["imports", "list", { status, cursor }] as const,
  details: () => ["imports", "detail"] as const,
  detail: (importId: string) => ["imports", "detail", importId] as const,
};
