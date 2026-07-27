---
type: acceptance-record
stage_id: P0-S01
main_task_id: P0-S01-T07
status: 已验收
verified_at: 2026-07-26T18:12:06Z
accepted_at: 2026-07-26T18:18:05Z
risk_level: L3
executor: Codex
---

# P0-S01-T07 SKU 制作选择与图片配置验证记录

## 结论

`P0-S01-T07` 已完成 final fix round 2、最终整分支复审与新鲜本地验证。最终整分支复审为规格符合性 PASS、代码质量 PASS，阻塞项和非阻塞项均为零；用户于 2026-07-27 明确回复“验收通过”，任务已由“已验证待验收”迁移为“已验收”。

本任务只实现后端领域、数据库与 API。T08 中文页面未开始；未创建 Celery 任务，未调用 OpenAI、1688 或 Ozon，未执行正式 VPS 发布或生产数据迁移。

## 新鲜本地全量门禁

执行环境：Windows、Python 3.12 后端 uv 环境、Node.js 前端环境。`uv` 初次因受限本地缓存无法初始化；在同一只读命令获得缓存访问后重跑，未修改锁文件。

| 命令 | 退出码 | 真实结果 |
|---|---:|---|
| `uv lock --check` | 0 | 解析并核对 67 个包 |
| `uv run ruff check .` | 0 | All checks passed |
| `uv run mypy app` | 0 | 58 个源码文件无问题 |
| `uv run pytest -q -p no:cacheprovider -rs` | 0 | 750 passed，0 failed，90 skipped |
| `uv run alembic upgrade head --sql` | 0 | 生成至 `0008_sku_production_configs` 的离线 PostgreSQL DDL |
| `npm.cmd audit --audit-level=low` | 0 | 0 vulnerabilities |
| `npm.cmd run lint` | 0 | TypeScript 无错误 |
| `npm.cmd test -- --run` | 0 | 1 个测试文件、1 项测试通过 |
| `npm.cmd run build` | 0 | Vite 生产构建成功，转换 28 个模块 |
| `scripts/验证-任务编号与状态.ps1` | 0 | 两次连续状态迁移后均通过 |
| `git diff --check` | 0 | 无空白错误 |

### 条件 skip 分类

- 89 项要求显式 `MIGRATION_TEST_DATABASE_URL`、精确数据库身份和破坏性测试开关；覆盖 catalog、imports、migrations、storage 和 production 的 PostgreSQL 迁移、约束、触发器、锁与并发路径。本机没有专用安全目标，因此不计为 PostgreSQL 通过。
- 1 项 MinIO 能力测试要求固定 Compose MinIO 测试环境；本机未运行该环境，因此不计为通过。
- 前端测试首次因沙箱无法写入 Vite 临时配置而未启动；在同一命令获得工作树临时写权限后，1 项测试通过。该首次环境权限失败不计为测试断言失败。

## PostgreSQL 16 权威专项与清理证据

当前 HEAD 的隔离 PostgreSQL 16 专项为 `13 passed in 246.11s`。它覆盖迁移 `0007 -> 0008 -> 0007 -> 0008`、并发 CAS、同键并发幂等、非法状态/数量、两种半尺寸证据、跨账户复合外键和批量保存点隔离。

隔离环境没有复用生产资源；本记录不保存主机、连接串、账号、密码、Token 或对象凭据。清理证据为：Hostinger API 查询项目列表返回 `[]`，SSH 精确只读检查确认本次临时容器、网络、目录和精确 test-runner 镜像均无残留。

## 规格符合性映射

| 规格要求 | 实现与证据 |
|---|---|
| 四状态、默认版本 0、数量和原因 | WP01 领域规则、WP02 数据库约束、WP04 服务；规则/模型/服务测试及后端全量通过 |
| 七类数量与数据库约束 | WP01/WP02；PostgreSQL 直接约束反例通过 |
| 尺寸证据与新快照失效 | WP01/WP04；受控词表、单位解析、摘要与再验证测试通过 |
| GET、PATCH、批量接口 | WP05/WP06；权限、404 隔离、422/409 与有序批量结果测试通过 |
| 幂等、CAS、保存点 | WP03/WP04/WP06/WP08；重放、版本冲突、并发与回滚测试通过 |
| 审计与敏感信息 | WP02/WP04；审计仅保存摘要和受限字段，测试不包含原始属性或资料不足原因 |
| 下游不调度 | WP07；无副作用 eligibility 端口测试覆盖全部阻断路径 |
| PostgreSQL 与迁移往返 | WP08；上述 PostgreSQL 16 权威专项 13 项通过 |

### Final fix round 1 错误码契约

`ProductionErrorCode` 的公开值集合现精确为规格第 13 节十码：`SKU_CONFIG_NOT_FOUND`、`SKU_CONFIG_VERSION_CONFLICT`、`SKU_CONFIG_IDEMPOTENCY_KEY_REUSED`、`SKU_CONFIG_SELECTION_INVALID`、`SKU_CONFIG_QUANTITY_INVALID`、`SKU_CONFIG_TOTAL_LIMIT_EXCEEDED`、`SKU_CONFIG_INSUFFICIENT_REASON_REQUIRED`、`SKU_CONFIG_NOT_ELIGIBLE`、`SKU_CONFIG_DIMENSION_EVIDENCE_REQUIRED`、`SKU_CONFIG_DIMENSION_EVIDENCE_STALE`，无额外公开值。

单类非整数或不在 `0..10` 返回 `SKU_CONFIG_QUANTITY_INVALID`；`SELECTED` 总数不在 `1..30` 返回 `SKU_CONFIG_TOTAL_LIMIT_EXCEEDED`；非 `INSUFFICIENT_DATA` 状态携带原因返回 `SKU_CONFIG_SELECTION_INVALID`。单项 API 将领域错误映射为 `422`，`NOT_FOUND` 映射为 `404`，版本与幂等冲突映射为 `409`；batch 保留逐项错误码。首轮聚焦 RED 为 `6 failed, 33 passed`；补充 `SELECTED` 原因组合 RED 为 `1 failed, 14 passed`。最终 rules/service/API/batch/eligibility 回归 `61 passed`，完整 production 回归 `97 passed, 9 skipped`。

### Final fix round 2 公开 API 契约

- 七类数量和单项/batch 的 `expected_version` 对 `true`、字符串 `"1"`、浮点 `1.0` 严格返回通用 `422 detail`，不泄漏 `SKU_CONFIG_*` 或内部 `_PRODUCTION_*` 码；领域层严格校验继续保留。
- `insufficient_reason` 在请求边界先 trim；规范化后 500 字符接受，501 字符返回 `422 SKU_CONFIG_SELECTION_INVALID`。PATCH、GET 和幂等重放返回规范化后的当前原因，其他状态返回 `null`。
- batch 每项返回规格字段 `status: SUCCEEDED | FAILED`；成功项有 `result`、失败项有 `error_code`，顺序、部分成功和 total31 逐项失败保持不变。
- 有效 RED 为 `55 failed, 36 passed`；首轮 GREEN 修正测试自身版本冲突设置后，最终聚焦 `91 passed`。production `148 passed, 9 skipped`，backend 全量 `750 passed, 90 skipped`；前端 lint、1 项测试和构建通过。

## 独立代码复审

round 2 前的整分支复审发现两个公开 API 契约 P1，本轮已修复并完成上述新鲜验证。round 2 增量复审为规格符合性 PASS、代码质量 PASS，阻塞项和非阻塞项为零；随后从 T07 基线到当前 HEAD 的最终整分支复审再次得到规格符合性 PASS、代码质量 PASS，阻塞项和非阻塞项为零。

## 已知限制、回滚与停止边界

- 本机 PostgreSQL 和 MinIO 条件项没有被写成通过；权威数据库覆盖以隔离 PostgreSQL 16 专项为准。
- 项目真实治理验证器对本次验收迁移通过；验收后发现的 Windows CRLF 治理负向夹具缺陷已使用换行无关匹配修复，连同后续暴露的同根因匹配和跨电脑 Codex Home 定位问题一起闭环，治理套件最终 `17 governance cases and current project root passed`。
- 应用回滚使用上一不可变镜像或上一代码提交；`0008` 降级只删除 T07 新增表，不修改 T05/T06 既有数据。已确认快照、上传对象、审计历史和导入状态不得因回滚被删除或静默覆盖。
- T07 已完成用户书面验收。T08 尚未批准、未开始；本次验收不授权部署 VPS，也不授权向 Ozon 写入数据。
