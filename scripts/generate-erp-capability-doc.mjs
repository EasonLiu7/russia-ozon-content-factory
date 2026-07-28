import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const data = JSON.parse(fs.readFileSync(path.join(root, "frontend/src/app/capabilityCatalog.data.json"), "utf8"));
const documentPath = path.join(root, "docs/product/光序ERP完整功能框架基线.md");
const containers = data.containers;
const entries = data.entries;
const lines = [
  "# 光序 ERP 完整功能框架基线", "", "> 此文件由 scripts/generate-erp-capability-doc.mjs 从 frontend/src/app/capabilityCatalog.data.json 生成；不要手工编辑。终局入口定义不等于已实现。", "",
  "## 九个界面级顶部容器与十六个正式领域", "", "| 顶部容器 | 正式领域 |", "|---|---|",
  ...containers.map(({ id, label }) => `| ${label} | ${data.domains.filter((domain) => domain.containerId === id).map((domain) => domain.label).join("、")} |`), "",
  "## 业务主链、履约模式与岗位", "", "- 主链：市场机会 → 货源发现 / 自有供应链 → 来源事实与快照 → 标准 SPU / SKU → 内容与图片资产 → 售前成本、定价与利润 → 平台商品草稿 → 店铺刊登与在线商品 → 销售订单与售后 → 采购 / 库存 / 平台仓履约分流 → 结算、真实利润与经营复盘。", "- 三种履约模式：跨境直发 / 按单采购；自营仓 / 第三方仓现货；平台仓 / 全托管 / 半托管备货。", "- 十四类岗位：老板 / 管理者、选品 / 商品开发、货源运营、商品专员、内容 / 视觉、定价人员、刊登 / 店铺运营、订单运营、客服 / 售后、采购人员、仓库人员、物流人员、财务人员、自动化 / 组织管理员。", "",
  "## 三端边界与状态规则", "", ...data.productBoundaries.map((boundary) => `- ${boundary}`), "- AVAILABLE 仅指经过验证的真实路由；CONTEXTUAL 仅从实体上下文进入；PLANNED 只显示说明页，不请求业务 API 或伪造数据。", "",
  "## 当前名称与业务归属纠偏", "", "| 当前名称或现状 | 正式纠正 | 原因 |", "|---|---|---|", ...data.corrections.map((correction) => `| ${correction.current} | ${correction.recommended} | ${correction.reason} |`), "",
  "## 完整入口目录", "",
];
for (const { id: containerId, label: containerLabel } of containers) {
  lines.push(`### ${containerLabel}`, "");
  const groups = [...new Map(entries.filter((entry) => entry.containerId === containerId).map((entry) => [entry.groupId, entry.groupLabel])).entries()];
  for (const [groupId, groupLabel] of groups) {
    lines.push(`#### ${groupLabel}`, "", "| 入口 | 领域 | 状态 | 定位 | 岗位 | 对象 | 未来能力 | 上游 | 下游 | 阶段 | 已有底座 | 缺失能力 |", "|---|---|---|---|---|---|---|---|---|---|---|---|");
    for (const entry of entries.filter((candidate) => candidate.containerId === containerId && candidate.groupId === groupId)) {
      const cell = (value) => Array.isArray(value) ? value.join("；") : value;
      lines.push(`| ${entry.label} | ${entry.domainLabel} | ${entry.status} | ${cell(entry.positioning)} | ${cell(entry.roles)} | ${cell(entry.businessObjects)} | ${cell(entry.futureCapabilities)} | ${cell(entry.upstream)} | ${cell(entry.downstream)} | ${entry.targetStage} | ${cell(entry.availableFoundation)} | ${cell(entry.missingCapabilities)} |`);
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
