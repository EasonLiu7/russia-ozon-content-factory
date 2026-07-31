import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const manifestPath = path.join(root, "docs/collaboration/collaboration-workstreams.json");
const catalogPath = path.join(root, "frontend/src/app/capabilityCatalog.data.json");
const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
const catalog = JSON.parse(fs.readFileSync(catalogPath, "utf8"));

const normalStatuses = new Set(manifest.statusOrder);
const exceptionStatuses = new Set(manifest.exceptionStatuses);
const catalogById = new Map(catalog.entries.map((entry) => [entry.id, entry]));
const seen = new Set();
const errors = [];

if (manifest.schemaVersion !== "1.0") errors.push("schemaVersion 必须为 1.0");
if (manifest.entries.length !== 13) errors.push(`协作者入口必须为 13 个，实际 ${manifest.entries.length}`);

for (const entry of manifest.entries) {
  if (seen.has(entry.entryId)) errors.push(`入口 ID 重复：${entry.entryId}`);
  seen.add(entry.entryId);
  const capability = catalogById.get(entry.entryId);
  if (!capability) {
    errors.push(`产品功能真源不存在入口：${entry.entryId}`);
    continue;
  }
  if (capability.label !== entry.title) errors.push(`${entry.entryId} 名称与产品真源不一致`);
  if (capability.implementationStatus !== entry.capabilityStatus) {
    errors.push(`${entry.entryId} 产品实施状态与功能真源不一致`);
  }
  if (capability.route !== entry.currentRoute) {
    errors.push(`${entry.entryId} 当前路由与产品真源不一致`);
  }
  if (!entry.targetRoute || !entry.targetRoute.includes(":organizationSlug") || !entry.targetRoute.includes(":workspaceSlug")) {
    errors.push(`${entry.entryId} 缺少组织与业务空间作用域的目标路由`);
  }
  if (!normalStatuses.has(entry.deliveryStatus) && !exceptionStatuses.has(entry.deliveryStatus)) {
    errors.push(`${entry.entryId} 协作状态非法：${entry.deliveryStatus}`);
  }
  if (![1, 2, 3].includes(entry.batch)) errors.push(`${entry.entryId} 批次非法`);
  if (!['L2', 'L3'].includes(entry.riskLevel)) errors.push(`${entry.entryId} 风险等级非法`);
  const prdAbsolute = path.join(root, entry.prdPath);
  if (!fs.existsSync(prdAbsolute)) {
    errors.push(`${entry.entryId} PRD 不存在：${entry.prdPath}`);
  } else {
    const prd = fs.readFileSync(prdAbsolute, "utf8");
    if (!prd.includes(`entry_id: ${entry.entryId}`)) errors.push(`${entry.entryId} PRD 缺少入口 ID`);
    if (!prd.includes(`title: ${entry.title}`)) errors.push(`${entry.entryId} PRD 名称不一致`);
    if (!prd.includes(`current_route: ${entry.currentRoute}`)) errors.push(`${entry.entryId} PRD 当前路由不一致`);
    if (!prd.includes(`target_route: ${entry.targetRoute}`)) errors.push(`${entry.entryId} PRD 目标路由不一致`);
    const requiredSections = [
      "## 1.",
      "## 2.",
      "## 3.",
      "## 4.",
      "## 5.",
      "## 6.",
      "## 7.",
      "## 8.",
      "## 9.",
      "## 10.",
      "## 11.",
    ];
    for (const section of requiredSections) {
      if (!prd.includes(section)) errors.push(`${entry.entryId} PRD 缺少章节 ${section}`);
    }
  }

  const statusIndex = manifest.statusOrder.indexOf(entry.deliveryStatus);
  if (statusIndex >= manifest.statusOrder.indexOf("PR_OPEN") && !entry.pullRequestUrl) {
    errors.push(`${entry.entryId} 到达 PR_OPEN 后必须记录 pullRequestUrl`);
  }
  if (statusIndex >= manifest.statusOrder.indexOf("CI_PASSED") && !entry.ciEvidence) {
    errors.push(`${entry.entryId} 到达 CI_PASSED 后必须记录 ciEvidence`);
  }
  if (statusIndex >= manifest.statusOrder.indexOf("TECH_VERIFIED") && !entry.technicalEvidence) {
    errors.push(`${entry.entryId} 到达 TECH_VERIFIED 后必须记录 technicalEvidence`);
  }
  if (statusIndex >= manifest.statusOrder.indexOf("PRODUCT_ACCEPTED") && !entry.productAcceptanceEvidence) {
    errors.push(`${entry.entryId} 到达 PRODUCT_ACCEPTED 后必须记录 productAcceptanceEvidence`);
  }
  if (statusIndex >= manifest.statusOrder.indexOf("MERGED") && !entry.mergeSha) {
    errors.push(`${entry.entryId} 到达 MERGED 后必须记录 mergeSha`);
  }
  if (statusIndex >= manifest.statusOrder.indexOf("DEPLOYED") && !entry.deploySha) {
    errors.push(`${entry.entryId} 到达 DEPLOYED 后必须记录 deploySha`);
  }
  if (entry.deliveryStatus === "BLOCKED" && !entry.blocker) errors.push(`${entry.entryId} 阻塞时必须记录 blocker`);
}

if (errors.length) {
  for (const error of errors) console.error(`COLLAB_VALIDATION_ERROR | ${error}`);
  process.exit(1);
}

console.log(`协作者任务真源验证通过：${manifest.entries.length} 个入口。`);
