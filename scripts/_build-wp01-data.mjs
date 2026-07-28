import fs from "node:fs";
import vm from "node:vm";

const source = fs.readFileSync(
  "C:/Users/Administrator/.codex/visualizations/2026/07/25/019f9864-d96a-7841-8d48-acbe2214daaa/guangxu-erp-navigation-map.html",
  "utf8",
);
const block = source.slice(source.indexOf("  const e ="), source.indexOf("  const roles ="));
const erp = vm.runInNewContext(`(() => { ${block}; return erp; })()`);
const containerIds = ["workbench", "sourcing", "product-content", "listing-store", "orders-service", "procurement-fulfillment", "automation", "data-finance", "system-ecosystem"];
const domainMatrix = [["workbench", "workbench"], ["market-selection", "source-hub", "source-hub", "source-hub"], ["product-hub", "content-ai", "content-ai"], ["listing-online-products", "pricing-profit", "listing-online-products", "store-operations"], ["orders-after-sales", "orders-after-sales", "orders-after-sales"], ["logistics-fulfillment", "procurement-suppliers", "procurement-suppliers", "inventory-warehouse", "logistics-fulfillment"], ["automation-center", "automation-center"], ["data-bi", "finance-settlement", "data-bi"], ["system-ecosystem", "system-ecosystem", "system-ecosystem", "system-ecosystem"]];
const domainLabels = { workbench: "工作台", "market-selection": "市场与选品", "source-hub": "货源中心", "product-hub": "商品中心", "content-ai": "内容与 AI", "pricing-profit": "定价与利润", "listing-online-products": "刊登与在线商品", "store-operations": "店铺运营", "orders-after-sales": "订单与售后", "procurement-suppliers": "采购与供应商", "inventory-warehouse": "库存与仓储", "logistics-fulfillment": "物流与履约", "automation-center": "自动化中心", "data-bi": "数据与 BI", "finance-settlement": "财务与结算", "system-ecosystem": "系统与生态" };
let serial = 0;
const capabilities = erp.flatMap((container, containerIndex) => container.groups.flatMap((group, groupIndex) => group.entries.map((entry, entryIndex) => {
  serial += 1;
  const domainId = domainMatrix[containerIndex][groupIndex];
  const ownedImport = containerIndex === 1 && groupIndex === 3 && entryIndex === 1;
  const collectionTasks = containerIndex === 1 && groupIndex === 1 && entryIndex === 7;
  const id = ownedImport ? "owned-product-import" : collectionTasks ? "source-collection-tasks" : `${domainId}-${String(serial).padStart(3, "0")}`;
  return { id, containerId: containerIds[containerIndex], containerLabel: container.name, domainId, domainLabel: domainLabels[domainId], groupId: `${domainId}-${String(groupIndex + 1).padStart(2, "0")}`, groupLabel: group.name, label: collectionTasks ? "采集任务" : entry.name, status: ownedImport ? "AVAILABLE" : "PLANNED", route: ownedImport ? "/imports" : `/workspace/capabilities/${id}`, positioning: entry.position, roles: entry.roles.split("、"), businessObjects: entry.objects.split("、"), futureCapabilities: entry.canDo, upstream: ["组织 → 业务空间 → 市场/站点 → 平台 → 店铺 → 仓库 → 时间"], downstream: [domainLabels[domainId]], targetStage: ownedImport ? "P0-S01（已验证底座）" : "后续阶段（不代表已实现）", availableFoundation: [ownedImport ? "P0-S01 已验证的导入、快照、SKU 拆分与审计底座" : "P0-S01 已验证的导入、快照、SKU 制作配置与实体审计底座"], missingCapabilities: [entry.boundary || entry.correction || "完整领域数据模型、权限、API、页面与端到端验证"] };
})));
process.stdout.write(JSON.stringify(capabilities, null, 2));
