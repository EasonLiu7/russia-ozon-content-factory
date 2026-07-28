import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const data = JSON.parse(fs.readFileSync(path.join(root, "frontend/src/app/capabilityCatalog.data.json"), "utf8"));
const documentPath = path.join(root, "docs/product/光序ERP完整功能框架基线.md");
const containers = [
  ["workbench", "工作台", "工作台"], ["sourcing", "选品与货源", "市场与选品、货源中心"],
  ["product-content", "商品与内容", "商品中心、内容与 AI"], ["listing-store", "刊登与店铺", "定价与利润、刊登与在线商品、店铺运营"],
  ["orders-service", "订单与客服", "订单与售后"], ["procurement-fulfillment", "采购与履约", "采购与供应商、库存与仓储、物流与履约"],
  ["automation", "自动化", "自动化中心"], ["data-finance", "数据与财务", "数据与 BI、财务与结算"], ["system-ecosystem", "系统与生态", "系统与生态"],
];
const lines = [
  "# 光序 ERP 完整功能框架基线", "", "> 此文件由 scripts/generate-erp-capability-doc.mjs 从 frontend/src/app/capabilityCatalog.data.json 生成；不要手工编辑。终局入口定义不等于已实现。", "",
  "## 九个界面级顶部容器与十六个正式领域", "", "| 顶部容器 | 正式领域 |", "|---|---|",
  ...containers.map(([, label, domains]) => `| ${label} | ${domains} |`), "",
  "## 业务主链、履约模式与岗位", "", "- 主链：市场机会 → 货源发现 / 自有供应链 → 来源事实与快照 → 标准 SPU / SKU → 内容与图片资产 → 售前成本、定价与利润 → 平台商品草稿 → 店铺刊登与在线商品 → 销售订单与售后 → 采购 / 库存 / 平台仓履约分流 → 结算、真实利润与经营复盘。", "- 三种履约模式：跨境直发 / 按单采购；自营仓 / 第三方仓现货；平台仓 / 全托管 / 半托管备货。", "- 十四类岗位：老板 / 管理者、选品 / 商品开发、货源运营、商品专员、内容 / 视觉、定价人员、刊登 / 店铺运营、订单运营、客服 / 售后、采购人员、仓库人员、物流人员、财务人员、自动化 / 组织管理员。", "",
  "## 三端边界与状态规则", "", "- app.yesri.fun 是客户 ERP；ops.yesri.fun 是内部后台；浏览器执行终端承载本机登录态、插件、验证码和人工接管。三端不得共享默认数据访问。", "- AVAILABLE 仅指经过验证的真实路由；CONTEXTUAL 仅从实体上下文进入；PLANNED 只显示说明页，不请求业务 API 或伪造数据。", "- /imports 固定为自有商品导入；采集任务是独立 PLANNED 入口；当前 SKU 实体能力称 SKU 制作配置；运行任务、触发器与计划、异常与人工接管替代旧队列术语。", "",
  "## 完整入口目录", "",
];
for (const [containerId, containerLabel] of containers) {
  lines.push(`### ${containerLabel}`, "");
  const groups = [...new Map(data.filter((entry) => entry.containerId === containerId).map((entry) => [entry.groupId, entry.groupLabel])).entries()];
  for (const [groupId, groupLabel] of groups) {
    lines.push(`#### ${groupLabel}`, "", "| 入口 | 领域 | 状态 | 定位 | 岗位 | 对象 | 未来能力 | 上游 | 下游 | 阶段 | 已有底座 | 缺失能力 |", "|---|---|---|---|---|---|---|---|---|---|---|---|");
    for (const entry of data.filter((candidate) => candidate.containerId === containerId && candidate.groupId === groupId)) {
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
  console.log(`能力目录文档检查通过：${data.length} 个入口。`);
} else {
  fs.writeFileSync(documentPath, rendered, "utf8");
  console.log(`已生成能力目录文档：${data.length} 个入口。`);
}
