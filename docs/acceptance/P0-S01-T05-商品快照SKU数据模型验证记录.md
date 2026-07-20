---
stage: P0-S01
task: P0-S01-T05
version: 1.1
risk: L3
status: 已实施待验证
date: 2026-07-20
commit_range: 410f1a3..7632bbf
---

# P0-S01-T05 商品快照 SKU 数据模型验证记录

## 验证结论

商品清单规范化、稳定商品与 SKU 身份、不可变采集快照、素材映射、真实身份候选决定、生命周期 CAS 与有效撤销、数据库事件总序和有界素材审计摘要已完成本地实现与回归。SQLite 领域测试、离线 PostgreSQL DDL、Ruff、mypy、治理门禁及独立整包复审通过；真实 PostgreSQL 条件测试因本机没有 Docker且未设置专用测试库变量而跳过，因此当前状态只能是“已实施待验证”，不能表述为 PostgreSQL 已通过或“已验证待验收”。

纠正修正包 `c226b9f..7632bbf` 已经逐包审查并完成独立整包复审，最终 Critical/Important 为 0。任务登记表同步推进到“已实施待验证”，不进入 T06。

## 范围与非范围

本次范围包括九张 catalog 表、`0004_catalog_snapshot_sku` 与追加 `0005_catalog_correction_event_order` 迁移、1.1 清单严格校验与语义摘要、快照原子落库与复用、稳定 SKU 身份和候选、候选确认/拒绝及图环门禁、生命周期 CAS/有效撤销、SKU 素材适用性、事件总序和有界追加式纠错，以及对应本地测试和文档。

本次不包含导入 API、异步 SKU 拆分、制作配置、前端页面、OpenAI/Ozon 调用、云端部署、SSH、GitHub 操作、生产数据迁移或 T04 已确认对象清理。catalog 只读引用 T04 已确认上传记录和对象 key，不修改或删除上传批次、上传项目及对象存储内容。

## 提交范围

提交范围使用 `410f1a3..7632bbf`，包含实施计划提交之后、从下一提交 `52a4fbd` 开始直至纠正修正包最终提交的全部 T05 实施与验证提交；这样不会因 Git 双点范围排除起点提交。

- `52a4fbd` 启动 T05 实施。
- `457b73e`、`c5186ba`、`c90cd3f` 完成并加固清单规范化与语义摘要。
- `3a5e070`、`ec42634`、`5029caf`、`917ffe0` 建立目录模型并加固账号范围、不可变和子记录重挂边界。
- `7ff7e4f`、`d059204` 完成快照原子落库、复用与并发冲突收敛。
- `5753f01`、`a1dd227` 完成稳定 SKU 身份、候选和商品范围内生命周期更新。
- `855f1ab` 完成 SKU 素材范围和追加式审计纠错。
- `c226b9f` 加固数据库安全、并发与不可变边界；`9aa6531` 固化用户批准的纠正执行层修正方案。
- `f2488a7` 追加 `0005`，建立事件总序、撤销数据库门禁和 PostgreSQL/SQLite 明确分层。
- `5c3cc33` 落实真实映射候选决定、图环门禁和映射撤销。
- `21b95c8`、`7bca296`、`7632bbf` 完成状态 CAS、有效撤销、连续撤销链所有权和自动更新后的基线分段。
- `0debb54` 将素材纠正审计改为有界描述符与流式摘要，并覆盖 101/10,000 对。

## 需求追踪

| 需求 | 实现与测试证据 |
|---|---|
| 严格 1.1 清单、URL/属性规范化、稳定摘要 | `test_canonicalization.py`、`test_semantic_digest.py` |
| 九张表、JSONB、复合范围外键、检查约束、索引 | `test_models.py`、`test_catalog_snapshot_sku_migration.py` |
| 稳定商品与 SKU、不可变快照和子记录 | `test_snapshot_service.py`、`test_snapshot_postgresql.py`、迁移触发器测试 |
| 身份候选只留证据并等待用户确认 | `test_sku_identity.py`、`test_snapshot_service.py`、`test_concurrent_changed_supplier_same_snapshot_creates_one_candidate_pair` |
| 生命周期同预期版本仅一方成功 | `test_sku_lifecycle.py`、`test_concurrent_lifecycle_compare_and_swap_has_one_winner` |
| 素材适用性和追加式纠错 | `test_asset_applicability.py`、`test_catalog_corrections.py` |
| 可靠事件总序、严格撤销和非法 legacy 失败关闭 | `test_catalog_snapshot_sku_migration.py`、`test_asset_applicability.py`、条件 PostgreSQL trigger/sequence 测试 |
| 定向候选决定、双出边/多节点环和撤销恢复 PENDING | `test_catalog_corrections.py` 的 mapping candidate/graph/revoke 用例 |
| SKU 状态 CAS、连续撤销、非最新撤销及自动更新边界 | `test_catalog_corrections.py` 的 status chain/rollback/baseline 用例 |
| 101 与 10,000 对有界素材审计和确定性流式摘要 | `test_asset_include_audit_is_bounded_for_exactly_101_effective_pairs`、`test_asset_include_audit_streams_a_deterministic_10000_pair_digest` |
| T04 已确认上传只读引用 | `test_repository.py`、`test_snapshot_service.py`、`test_cleanup_uses_strict_seven_day_boundary_and_excludes_confirmed_and_cleaned` |

## 本地命令证据

| 命令 | 结果 | 退出码 | 计时 |
|---|---|---:|---:|
| `backend/.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q tests/catalog`（从 `backend` 执行） | `146 passed, 11 skipped in 4.10s` | 0 | 4.10s |
| `backend/.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q tests/migrations`（从 `backend` 执行） | `11 passed, 40 skipped in 0.70s` | 0 | 0.70s |
| `backend/.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q tests`（从 `backend` 执行） | `427 passed, 63 skipped in 11.84s` | 0 | 11.84s |
| `backend/.venv/Scripts/python.exe -m ruff check --no-cache backend/app backend/tests` | `All checks passed!` | 0 | — |
| `backend/.venv/Scripts/python.exe -m mypy --no-incremental backend/app` | `Success: no issues found in 37 source files` | 0 | — |
| `backend/.venv/Scripts/python.exe -m alembic upgrade head --sql`（从 `backend` 执行） | 生成 `0001` 至 `0005_catalog_correction_event_order` 的 PostgreSQL 离线 SQL | 0 | — |

全量测试另以 `-rs` 复核跳过原因。其中 62 项为未配置 `MIGRATION_TEST_DATABASE_URL` 的 PostgreSQL 迁移、sequence/default、触发器、锁和并发测试，1 项为缺少固定 Compose MinIO 测试环境；两类 skip 都不计作集成通过。

治理测试、`git diff --check` 和提交后工作区检查在本记录提交前后分别执行，结果见最终提交与工作包报告。

## 安全与并发矩阵

| 门禁 | 现有或补充测试 | 本地结论 |
|---|---|---|
| 跨账号、商品、快照的商品、SKU、素材、映射、候选和纠错引用失败 | `test_scope_foreign_keys_are_named_composite_and_restrict_delete`、`test_catalog_migration_rejects_cross_scope_duplicate_and_invalid_values`、`test_existing_cross_product_or_snapshot_target_is_scope_mismatch`、`test_postgresql_cross_account_unconfirmed_and_draft_conflicts_are_rejected` | SQLite/元数据通过；真实复合外键待 PG |
| 未确认批次/项目、元数据不符、缺失或额外素材失败 | `test_unconfirmed_upload_item_is_rejected`、`test_unconfirmed_batch_and_manifest_item_mismatch_are_rejected`、新增 `test_postgresql_rejects_missing_or_extra_manifest_asset` | 前三类本地通过；集合补测待 PG |
| 已确认快照及子记录不能直接更新/删除，纠错不能更新/删除 | `test_catalog_snapshot_rejects_confirmed_updates`、`test_catalog_snapshot_rejects_confirmed_delete`、`test_confirmed_snapshot_children_reject_update_and_delete`、`test_catalog_corrections_are_append_only` | 触发器用例待 PG；离线 DDL 已确认对象存在 |
| DRAFT 子记录不能改挂到 CONFIRMED 快照 | `test_draft_child_cannot_move_to_confirmed_snapshot` | 待 PG |
| 重复商品、语义快照、供应商 SKU、候选在并发下收敛 | `test_concurrent_begin_creates_one_source_product`、`test_concurrent_same_semantics_creates_one_confirmed_snapshot`、`test_concurrent_different_snapshots_reuse_one_supplier_sku`、`test_concurrent_changed_supplier_same_snapshot_creates_one_candidate_pair`；最后一项固定双方首次 digest 查询均为空，并断言同一 confirmed snapshot、一个 created/一个 reused、同向候选 pair 恰好一条 | 待 PG |
| 相同 `row_version` 只有一个更新成功 | `test_lifecycle_update_is_single_statement_compare_and_swap`、`test_concurrent_lifecycle_compare_and_swap_has_one_winner` | SQL 形状本地通过；竞争待 PG |
| 重复撤销只有一个成功 | `test_revoke_is_append_only_and_duplicate_or_revoke_of_revoke_is_rejected`、`test_concurrent_duplicate_revoke_has_one_winner` | 顺序路径通过；锁竞争待 PG |
| 图中途失败无部分快照子记录，attempt 仍可结束为 FAILED | `test_unexpected_child_integrity_failure_rolls_back_new_snapshot_graph`、`test_snapshot_failure_keeps_pending_attempt_and_can_finish_failed_without_leaking_input`、`test_postgresql_mid_graph_failure_rolls_back_all_new_children` | SQLite 通过；PG 事务补证待执行 |
| T04 已确认对象和记录不修改、不删除 | `test_cleanup_uses_strict_seven_day_boundary_and_excludes_confirmed_and_cleaned`、catalog 服务只读上传仓储路径 | 本地通过；语义重复产生的冗余 confirmed 对象明确保留 |

## PostgreSQL 待验证项

以下事实尚未在真实 PostgreSQL 上验证：

- `0004` 九张表、复合外键和检查约束的真实安装结果。
- `base -> head -> base -> head` 迁移往返。
- PL/pgSQL 快照、子记录和纠错触发器。
- `0005` sequence/default/RETURNING、全局 `event_order` 唯一约束、非法 legacy 失败关闭和 supersede INSERT trigger。
- 语义快照、供应商 SKU 和身份候选的并发唯一冲突收敛。
- `row_version` CAS 的真实并发竞争。
- 重复撤销的行锁竞争。

允许的隔离补证命令模板如下；占位符不得替换为生产库，也不得在记录中保存真实密码：

```powershell
cd backend
$env:MIGRATION_TEST_DATABASE_URL = 'postgresql+psycopg://<测试用户>:<测试密码>@<测试主机>/<名称含test或verify的专用临时库>'
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q tests/migrations/test_catalog_snapshot_sku_migration.py tests/catalog/test_snapshot_postgresql.py
```

## 云端与回滚边界

本工作包未执行云端访问、上传、SSH、远程容器、GitHub 写入或真实数据库操作。本机只读探针结果为 `docker=ABSENT`、`MIGRATION_TEST_DATABASE_URL=UNSET`。没有使用非专用数据库，没有放宽测试库名必须包含 `test`/`verify` 的保护，也没有执行生产 downgrade。

应用代码可回退到 T05 前提交，但已确认快照、T04 已确认上传记录和原始对象不随应用回退删除；迁移降级只能对经过备份的隔离测试环境执行，生产降级需要另行批准。

## 已知限制

唯一阻断完整验收的 concern 是缺少真实 PostgreSQL 验证证据。MinIO 条件能力测试也因本机没有固定 Compose 环境而跳过，但本工作包未修改对象存储能力；T04 已确认对象不清理的边界已作为显式风险保留。
