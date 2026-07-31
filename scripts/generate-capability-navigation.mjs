import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const sourcePath = path.join(root, "frontend", "src", "app", "capabilityCatalog.data.json");
const outputPath = path.join(root, "frontend", "src", "app", "capabilityNavigation.data.json");
const source = JSON.parse(fs.readFileSync(sourcePath, "utf8"));

const entries = source.entries.map((entry) => ({
  id: entry.id,
  containerId: entry.containerId,
  containerLabel: entry.containerLabel,
  domainId: entry.domainId,
  domainLabel: entry.domainLabel,
  groupId: entry.groupId,
  groupLabel: entry.groupLabel,
  label: entry.label,
  status: entry.status,
  implementationStatus: entry.implementationStatus,
  primaryBusinessObject: entry.primaryBusinessObject,
  route: entry.route,
  targetStage: entry.targetStage,
}));
const rendered = `${JSON.stringify({ schemaVersion: source.schemaVersion, containers: source.containers, domains: source.domains, entries }, null, 2)}\n`;

if (process.argv.includes("--check")) {
  if (!fs.existsSync(outputPath) || fs.readFileSync(outputPath, "utf8") !== rendered) {
    console.error("轻量导航投影与产品功能真源不一致；请运行 node scripts/generate-capability-navigation.mjs。");
    process.exit(1);
  }
  console.log(`轻量导航投影检查通过：${entries.length} 个入口。`);
} else {
  fs.writeFileSync(outputPath, rendered, "utf8");
  console.log(`已生成轻量导航投影：${entries.length} 个入口。`);
}
