import type { ImportJobStatus } from "./api";

export const importQueryKeys = {
  all: ["imports"] as const,
  lists: () => ["imports", "list"] as const,
  list: (status: ImportJobStatus | null, cursor: string | null) =>
    ["imports", "list", { status, cursor }] as const,
  details: () => ["imports", "detail"] as const,
  detail: (importId: string) => ["imports", "detail", importId] as const,
};
