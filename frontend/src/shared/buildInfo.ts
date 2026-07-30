export const APP_CHANNELS = ["beta", "preview", "app", "ops"] as const;

export type AppChannel = (typeof APP_CHANNELS)[number];

export function readAppChannel(): AppChannel {
  const value = import.meta.env.VITE_APP_CHANNEL;
  return APP_CHANNELS.includes(value as AppChannel)
    ? (value as AppChannel)
    : "app";
}

export type BuildInfo = {
  channel: AppChannel;
  gitSha: string;
  version: string;
};

type RawBuildInfo = {
  channel?: unknown;
  gitSha?: unknown;
  version?: unknown;
};

export function parseBuildInfo(raw: RawBuildInfo): BuildInfo {
  if (
    typeof raw.channel !== "string" ||
    !APP_CHANNELS.includes(raw.channel as AppChannel)
  ) {
    throw new Error(
      `VITE_APP_CHANNEL 必须是 ${APP_CHANNELS.join("、")} 之一。`,
    );
  }
  if (
    typeof raw.gitSha !== "string" ||
    !/^[0-9a-f]{12,40}$/i.test(raw.gitSha)
  ) {
    throw new Error("VITE_GIT_SHA 必须是 12 至 40 位 Git 提交哈希。");
  }
  if (typeof raw.version !== "string" || raw.version.trim().length === 0) {
    throw new Error("VITE_APP_VERSION 不能为空。");
  }

  return {
    channel: raw.channel as AppChannel,
    gitSha: raw.gitSha,
    version: raw.version,
  };
}

export function readBuildInfo(): BuildInfo {
  return parseBuildInfo({
    channel: import.meta.env.VITE_APP_CHANNEL,
    gitSha: import.meta.env.VITE_GIT_SHA,
    version: import.meta.env.VITE_APP_VERSION,
  });
}

export function tryReadBuildInfo(): BuildInfo | null {
  try {
    return readBuildInfo();
  } catch {
    return null;
  }
}
