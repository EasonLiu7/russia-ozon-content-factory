import type { ThemeConfig } from "antd";

export const APP_THEME: ThemeConfig = {
  cssVar: { prefix: "gx-antd" },
  token: {
    borderRadius: 8,
    colorBgContainer: "#ffffff",
    colorBgLayout: "#e8edf2",
    colorBorder: "#d0d8e2",
    colorPrimary: "#e9472d",
    colorText: "#142033",
    colorTextSecondary: "#56657a",
    controlOutline: "rgba(244, 81, 53, 0.34)",
    fontFamily:
      '"Inter", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif',
  },
  components: {
    Button: {
      controlOutlineWidth: 3,
    },
    Layout: {
      bodyBg: "#e8edf2",
      headerBg: "#ffffff",
      siderBg: "#edf1f5",
    },
    Table: {
      borderColor: "#d0d8e2",
      headerBg: "#f3f6f8",
      headerColor: "#26354a",
      headerSplitColor: "#d0d8e2",
      rowHoverBg: "#fff4ef",
    },
  },
};
