import type { ThemeConfig } from "antd";

export const APP_THEME: ThemeConfig = {
  cssVar: { prefix: "gx-antd" },
  token: {
    borderRadius: 8,
    colorBgContainer: "var(--gx-surface)",
    colorBgLayout: "var(--gx-page)",
    colorBorder: "var(--gx-border)",
    colorPrimary: "var(--gx-primary)",
    colorText: "var(--gx-text)",
    colorTextSecondary: "var(--gx-text-secondary)",
    controlOutline: "var(--gx-focus)",
    fontFamily:
      '"Inter", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif',
  },
  components: {
    Button: {
      controlOutlineWidth: 3,
    },
    Layout: {
      bodyBg: "var(--gx-page)",
      headerBg: "var(--gx-surface)",
      siderBg: "var(--gx-nav)",
    },
  },
};
