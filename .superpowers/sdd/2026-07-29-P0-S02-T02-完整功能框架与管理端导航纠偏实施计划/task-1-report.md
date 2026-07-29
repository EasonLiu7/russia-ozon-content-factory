# WP01 执行报告

## 修改文件

- 新增产品真源：docs/product/光序ERP完整功能框架基线.md。
- 新增前端结构化目录：frontend/src/app/capabilityCatalog.ts。
- 新增定向测试：frontend/src/app/capabilityCatalog.test.ts。
- 同一提交纳入工作树中已有、已通过治理验证的 T01 阻塞和 T02 登记投影改动。

## TDD 证据

- RED：在目录模块尚不存在时执行 npm.cmd test -- --run src/app/capabilityCatalog.test.ts --maxWorkers=1；Vitest 因无法解析 ./capabilityCatalog 退出 1，证明测试确实覆盖新增目录。
- GREEN：同一命令通过，1 个测试文件、5 个测试通过。
- 类型检查：npm.cmd run lint 通过。

## 治理与差异验证

- powershell -NoProfile -ExecutionPolicy Bypass -File scripts/验证-任务编号与状态.ps1 -ProjectRoot .：通过。
- git diff --check：通过。

## 自审与剩余风险

- 目录严格区分唯一真实 AVAILABLE 路由 /imports、三个实体上下文 CONTEXTUAL 入口，以及统一能力说明路由下的 PLANNED 入口。
- 本工作包不新增任何业务 API、空页面、伪接口、外部写入或部署变更。
- 初始 commit SHA：1a3580269d2fdd811a5b4edd5c0b05e059e56705。

## Fix round 1

修复前 HEAD 为 1a3580269d2fdd811a5b4edd5c0b05e059e56705；将完整 164 个已批准蓝图入口写入 JSON 单一真源，移除通用种子，并将 06 的本地日期更新为 2026-07-29，不修改登记表历史 UTC 时间。

Fix1 commit 1ecd36764d07cb41b729913fef02ad0c52b0906a 的生成器 --check 未通过，原因是它只做名称包含检查而不是由 JSON 渲染文档；该结果不计为通过。

## Fix round 2

- RED：新增 parser 破坏测试后，测试因 parseCapabilityCatalog 不存在而失败。
- GREEN：实现 fail-closed parser，校验 9 容器、16 领域、30 分组、164 入口、容器计数、唯一 ID、状态路由与全部元数据；破坏输入均被拒绝。
- 文档：生成器从 JSON 写入产品文档，随后 --check 逐字节通过。
- 验证：Vitest 6/6、tsc lint、治理验证与 git diff --check 均退出 0。

## Fix round 3

修复前 SHA：624128b3acf3b4b07dde512c4639f8500ca423bb。JSON 升级为包含容器、领域、岗位、业务主链、履约模式、三端边界、22 条纠偏与 164 个入口的单一产品模型；parser 对整个对象 fail-closed，生成器从该对象生成文档。

- RED：新增产品模型断言在 ERP_PRODUCT_MODEL 未导出时失败。
- GREEN：Vitest 8/8、tsc lint、生成器与 --check 通过；--check 输出“能力目录文档检查通过：164 个入口。”。

## Fix round 4

修复前 HEAD 与 fix3 commit 均为 `17c6b790025c0493d10ba9daafa7690f965f6083`。本轮只收紧 WP01 的 JSON 产品模型、fail-closed parser、文档生成器和相关测试：业务主链、履约模式与岗位由 JSON 逐项生成；新增结构化三端全局边界政策；批准基线固定为 14 个岗位、11 个主链节点、3 种履约模式和 3 个产品端边界。

- RED：在 `frontend` 执行 `npm.cmd test -- --run src/app/capabilityCatalog.test.ts --maxWorkers=1`，退出 1；共 13 项，8 通过、5 失败。四项删项破坏测试证明旧 parser 会接受少一个角色、主链节点、履约模式或产品边界，另一项证明 `boundaryPolicy` 缺失。
- GREEN：同一命令退出 0，1 个测试文件、13/13 通过；新增测试同时验证三个 `boundaryPolicy` 字段任一为空都会 fail closed。
- 生成：在仓库根执行 `node scripts/generate-erp-capability-doc.mjs`，退出 0，输出“已生成能力目录文档：164 个入口。”。
- 逐字节检查：在仓库根执行 `node scripts/generate-erp-capability-doc.mjs --check`，退出 0，输出“能力目录文档检查通过：164 个入口。”。
- 类型检查：在 `frontend` 执行 `npm.cmd run lint`，退出 0。
- 治理：在仓库根执行 `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/验证-任务编号与状态.ps1 -ProjectRoot .`，退出 0，输出“任务编号与状态一致性验证通过。”。
- 差异：在仓库根执行 `git diff --check`，退出 0。
- 自审：改动仅涉及 JSON 产品模型、目录 parser/测试、生成器、生成文档与本报告；未修改 backend、导航、导入、主题或部署。终局入口仍只代表已定义能力，不代表已实现。
