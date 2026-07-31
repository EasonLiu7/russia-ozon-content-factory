import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const data = JSON.parse(fs.readFileSync(path.join(root, "frontend/src/app/capabilityCatalog.data.json"), "utf8"));
const documentPath = path.join(root, "docs/product/光序ERP完整功能框架基线.md");
const containers = data.containers;
const entries = data.entries;
const implementationLabels = {
  IMPLEMENTED: "已实现",
  PARTIAL: "部分实现",
  NOT_IMPLEMENTED: "未实现",
};
const implementationCounts = Object.fromEntries(
  Object.keys(implementationLabels).map((status) => [
    status,
    entries.filter((entry) => entry.implementationStatus === status).length,
  ]),
);
const lines = [
  "# 光序 ERP 产品功能真源", "", `> Schema ${data.schemaVersion}。此文件由 scripts/generate-erp-capability-doc.mjs 从 frontend/src/app/capabilityCatalog.data.json 生成；不要手工编辑。路由可达不等于功能完成。`, "",
  "## 真实实施状态", "", `- 已实现：${implementationCounts.IMPLEMENTED} 个。必须完整满足页面、API、状态机、权限与端到端完成标准。`, `- 部分实现：${implementationCounts.PARTIAL} 个。入口或部分底座存在，但不允许宣传为完整可用。`, `- 未实现：${implementationCounts.NOT_IMPLEMENTED} 个。仅保留产品定义与完成标准。`, "",
  "## 九个界面级顶部容器与十六个正式领域", "", "| 顶部容器 | 正式领域 |", "|---|---|",
  ...containers.map(({ id, label }) => `| ${label} | ${data.domains.filter((domain) => domain.containerId === id).map((domain) => domain.label).join("、")} |`), "",
  "## 业务主链", "", `完整主链：${data.businessFlow.join(" → ")}。`, "",
  "## 履约模式", "", ...data.fulfillmentModes.map((mode) => `- ${mode}`), "",
  "## 岗位", "", ...data.roles.map((role) => `- ${role}`), "",
  "## 三端边界与状态规则", "", ...data.productBoundaries.map((boundary) => `- ${boundary}`), "",
  "### 全局边界政策", "", `- 跨端隔离：${data.boundaryPolicy.crossSurfaceIsolation}`, `- 内部人员默认访问：${data.boundaryPolicy.internalStaffDefaultAccess}`, `- 客户工单协助：${data.boundaryPolicy.supportAccess}`, "",
  "- `status` 只描述路由形态：AVAILABLE 可直接到达、CONTEXTUAL 从实体上下文进入、PLANNED 仅有说明页。", "- `implementationStatus` 才描述真实完成度：IMPLEMENTED 已实现、PARTIAL 部分实现、NOT_IMPLEMENTED 未实现。两者不得混用。", "",
  "## 当前名称与业务归属纠偏", "", "| 当前名称或现状 | 正式纠正 | 原因 |", "|---|---|---|", ...data.corrections.map((correction) => `| ${correction.current} | ${correction.recommended} | ${correction.reason} |`), "",
  "## 完整入口目录", "",
];
for (const { id: containerId, label: containerLabel } of containers) {
  lines.push(`### ${containerLabel}`, "");
  const groups = [...new Map(entries.filter((entry) => entry.containerId === containerId).map((entry) => [entry.groupId, entry.groupLabel])).entries()];
  for (const [groupId, groupLabel] of groups) {
    lines.push(`#### ${groupLabel}`, "", "| 入口 ID | 入口 | 领域 | 路由形态 | 实施状态 | 核心业务对象 | 页面结构 | 完成标准 | 定位 | 岗位 | 全部对象 | 未来能力 | 上游 | 下游 | 阶段 | 已有底座 | 缺失能力 |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|");
    for (const entry of entries.filter((candidate) => candidate.containerId === containerId && candidate.groupId === groupId)) {
      const cell = (value) => (Array.isArray(value) ? value.join("<br>") : value).replaceAll("|", "\\|");
      lines.push(`| ${entry.id} | ${entry.label} | ${entry.domainLabel} | ${entry.status} | ${implementationLabels[entry.implementationStatus]} | ${cell(entry.primaryBusinessObject)} | ${cell(entry.pageStructure)} | ${cell(entry.completionCriteria)} | ${cell(entry.positioning)} | ${cell(entry.roles)} | ${cell(entry.businessObjects)} | ${cell(entry.futureCapabilities)} | ${cell(entry.upstream)} | ${cell(entry.downstream)} | ${entry.targetStage} | ${cell(entry.availableFoundation)} | ${cell(entry.missingCapabilities)} |`);
    }
    lines.push("");
  }
}
const rendered = `${lines.join("\n").replace(/\n+$/, "")}\n`;
if (process.argv.includes("--check")) {
  if (!fs.existsSync(documentPath) || fs.readFileSync(documentPath, "utf8") !== rendered) {
    console.error("能力目录文档与 JSON 真源不一致；请运行 node scripts/generate-erp-capability-doc.mjs。");
    process.exit(1);
  }
  console.log(`能力目录文档检查通过：${entries.length} 个入口。`);
} else {
  fs.writeFileSync(documentPath, rendered, "utf8");
  console.log(`已生成能力目录文档：${entries.length} 个入口。`);
}
