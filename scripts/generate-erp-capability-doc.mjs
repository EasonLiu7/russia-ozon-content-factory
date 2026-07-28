import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const data = JSON.parse(
  fs.readFileSync(path.join(root, "frontend/src/app/capabilityCatalog.data.json"), "utf8"),
);
const documentPath = path.join(root, "docs/product/光序ERP完整功能框架基线.md");
const document = fs.readFileSync(documentPath, "utf8");

if (process.argv.includes("--check")) {
  const missing = data.filter(({ label }) => !document.includes(label));
  if (missing.length > 0) {
    throw new Error(`产品文档缺少能力目录入口：${missing.map(({ label }) => label).join("、")}`);
  }
  console.log(`能力目录与产品文档一致：${data.length} 个入口。`);
  process.exit(0);
}

process.stdout.write(document);
