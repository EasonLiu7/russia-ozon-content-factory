---
type: acceptance-record
stage_id: P0-S01
main_task_id: P0-S01-T06
status: 已验收
verified_at: 2026-07-26T11:18:01Z
accepted_at: 2026-07-26T11:45:27Z
risk_level: L3
executor: Codex
---

# P0-S01-T06 幂等导入与异步 SKU 拆分验证记录

## 结论

`P0-S01-T06` 已完成实现、真实 Hostinger 隔离集成验证、本地全量门禁和独立代码复审，并于 2026-07-26T11:45:27Z 获得用户验收。独立复审最终为 PASS，没有未解决的 Critical 或 Important。当前未进入 T07，未部署生产环境，未向 Ozon 写入数据。

对应实现基线为 `52bc6a1`；WP09 测试收集修复、契约修复和本验证记录由 `9356300` 固化。用户验收事件由后续治理提交登记。

## 本地全量门禁

执行环境：Windows、Python 3.12 后端 uv 环境、Node.js 前端环境。执行窗口为 2026-07-26T10:37:15Z 至 2026-07-26T11:16Z。

| 命令 | UTC 时间 | 退出码 | 真实结果 |
|---|---|---:|---|
| `uv lock --check` | 2026-07-26T11:07Z | 0 | 解析并核对 67 个包 |
| `uv run ruff check .` | 2026-07-26T11:15Z | 0 | All checks passed |
| `uv run mypy app` | 2026-07-26T11:07Z | 0 | 48 个源码文件无问题 |
| `uv run pytest -q -p no:cacheprovider -rs` | 2026-07-26T11:16Z | 0 | 599 passed，0 failed，80 skipped |
| `npm.cmd audit --audit-level=low` | 2026-07-26T11:09Z | 0 | 0 vulnerabilities |
| `npm.cmd run lint` | 2026-07-26T11:09Z | 0 | TypeScript 无错误 |
| `npm.cmd test -- --run` | 2026-07-26T11:09:13Z | 0 | 1 个测试文件、1 项测试通过 |
| `npm.cmd run build` | 2026-07-26T11:09Z | 0 | Vite 生产构建成功，转换 28 个模块 |
| `git diff --check` | 2026-07-26T11:22Z | 0 | 治理文档同步后的最终检查无空白错误；仅 Windows 行尾提示 |
| `scripts/验证-任务编号与状态.ps1` | 2026-07-26T11:18Z | 0 | 第一条状态迁移后治理一致性通过 |
| `scripts/验证-任务编号与状态.ps1` | 2026-07-26T11:22Z | 0 | 第二条状态迁移及全部治理文档同步后一致性通过 |

### 本地条件跳过分类

- 79 项要求显式的 `MIGRATION_TEST_DATABASE_URL`、精确数据库身份和破坏性测试开关，覆盖 catalog、imports、migrations、storage 的 PostgreSQL 迁移、触发器、锁和并发路径。本机没有专用 PostgreSQL 目标，因此这些项目是条件跳过，不计作本地通过。
- 1 项 MinIO 能力测试要求固定 Compose MinIO 测试环境，本机未运行该环境，因此条件跳过，不计作本地通过。
- 上述真实 PostgreSQL、Redis、MinIO 和 Celery 范围由下节第五次 Hostinger 隔离门禁提供独立运行证据。

## 第五次 Hostinger 隔离集成证据

验证基线：`52bc6a1`。隔离测试环境没有复用生产业务资源，也没有在本文记录主机地址、连接串、Token、密码、对象凭据或 `.env` 内容。

| 组件 | 真实版本 |
|---|---|
| PostgreSQL | 16.9 |
| Redis | 7.4.2 |
| MinIO | RELEASE.2025-04-22 |
| Celery | 5.5.3 |

真实容器门禁结果为 `545 passed, 14 skipped`。14 个 skip 全部是 Linux 环境明确跳过的 Windows 控制器探针；PostgreSQL、Redis、MinIO 和 Celery 集成项均真实执行。

已验证的恢复链路：

- 发件箱通过真实 Redis/Celery broker 完成持久投递。
- broker 故障后发件箱恢复为可领取状态，清除租约，并由 Beat/Worker 有界恢复。
- post-catalog 独立进程按预期以退出码 `91` 崩溃。
- 租约到期后对同一确定性 task id 重复投递两次，最终复用同一快照、同一对象和单一 SKU，证明至少一次投递、崩溃恢复与重复消息幂等闭环。

清理经过三重确认：

1. 验证脚本输出 `CLEANUP_VERIFIED`。
2. SSH 对本次随机 Compose project、容器、卷、网络、镜像和临时目录逐项精确查询，均为零残留。
3. Hostinger API 查询 Docker project 列表返回空列表。

## WP09 三次用户批准的窄范围例外

1. 允许仅修改 `backend/pyproject.toml`，固定 pytest `--import-mode=importlib`。修复前完整收集因两个同名 `test_models.py` 产生 import mismatch；修复后两文件共 20 项测试均被收集。
2. 允许把跨目录复用 fixture/helper 从 `tests.accounts.conftest` 和测试模块迁移到专用非 conftest、非 test 插件，根 conftest 只注册专用插件。定向收集 147 项成功，受影响定向测试 `127 passed`。
3. 允许仅修正 `backend/tests/test_compose_contract.py`，使契约识别 `x-backend-environment` 锚点和 backend/worker/scheduler 引用。独立审查随后指出字符串检查可能被注释欺骗；在相同批准范围内改为 PyYAML 6.0.3 `yaml.safe_load`，精确比较展开映射并验证其他服务不获得应用环境键、MinIO 无主机端口。定向结果 `3 passed`。

三次例外均只修复测试收集或测试契约，没有扩大 T06 业务架构，没有修改生产 Compose、配置或应用代码。

## 独立代码审查

独立审查覆盖：

- API 与 Worker 账号隔离；
- 幂等键、请求摘要、状态允许边和终态；
- 发件箱原子性、租约、代次和 PostgreSQL `SKIP LOCKED`；
- Celery 至少一次投递、重复执行和崩溃恢复；
- T05 恢复入口边界；
- 敏感字段、日志、审计和错误响应；
- 迁移、触发器、回滚和恢复。

最终复审结论为 PASS，无未解决 Critical/Important。审查期间唯一 WP09 Important 是 Compose 字符串契约可能产生注释假阳性，已改为 YAML 结构解析，定向、Ruff 和后端全量测试复验通过。

## 已知限制与技术债

- 本机 PostgreSQL/MinIO 条件项没有被写成通过；真实覆盖以 Hostinger 隔离门禁为准。
- Compose 的 backend、worker、scheduler 当前共用统一 `Settings/build_container` 环境映射，因此 scheduler 也会收到 S3 配置。当前 scheduler 只运行受控 Beat 调度，不直接使用或输出 S3 凭据，未发现运行时泄漏；但这不符合长期最小权限目标，后续部署加固应拆分 API、Worker、scheduler 的配置集合。
- T07 逐 SKU 制作选择与图片配置仍未开始；本记录不构成 T07 授权。
- 当前没有生产部署、生产数据库迁移或 Ozon 写入。

## 回滚与停止边界

- T06 应用回滚使用上一不可变镜像或上一代码提交；PostgreSQL 迁移按已验证的 Alembic 路径处理。
- 已确认快照、上传对象、审计历史和导入状态不得因应用回滚被删除或静默覆盖。
- T06 已验收；T07 尚未批准，因此继续停止在 T06 边界，不部署 VPS，不推送 Ozon。
