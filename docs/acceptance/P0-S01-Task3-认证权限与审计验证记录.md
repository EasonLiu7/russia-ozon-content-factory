# P0-S01 Task 3 单账号认证、权限与审计验证记录

## 验证结论与边界

本记录覆盖 `cacd75c` 之后至本验收提交的 Task 3 代码、迁移、测试和构建修复。当前结论为“Task 3 已完成，待用户验收”；Task 4 未开始。本阶段没有创建前端登录页，没有调用 OpenAI、1688 或 Ozon，没有向云端部署生产服务，也没有推送远程分支。

## 提交范围

- 配置、数据库入口和生产安全门禁：`6ef4c3c`、`433aa48`。
- 单账号角色能力与密码规则：`6d11c68`、`abe293e`。
- 敏感字段拦截和追加审计：`aaf2991`、`94b68b5`、`baabf2a`。
- 不透明会话和 Redis 登录限流：`ab45a5b`、`a1be6e2`。
- 主管理账号初始化、认证和密码重置：`768e15e`、`dd44314`、`79ac23a`。
- 同源认证 API、请求 ID 和脱敏日志：`bda829e`、`ad286ba`、`1ed5742`。
- PostgreSQL 初始迁移与不可变审计：`ffd6bbc`、`c36c4c1`。
- 本验收提交：修复后端 test 镜像可构建性；统一 HTTP 响应与认证审计请求 ID；补能力拒绝审计；把认证安全配置接入 Compose；建立 Caddy 固定地址、可信代理和 XFF 覆写边界；修复 TTL 环境字符串解析；补 Docker/Compose/认证/配置契约测试并同步验收与项目真源。

## TDD RED / GREEN 摘要

各子任务的逐条命令与原始结果保存在 `.superpowers/sdd/task3-task-1-report.md` 至 `task3-task-7-report.md`。关键证据如下：

| 范围 | RED 证据 | 最终 GREEN 证据 |
|---|---|---|
| 安全配置 | 配置模块不存在；审查补测复现生产 SQLite/无效 URL 未被拒绝 | 生产只接受 `postgresql+psycopg`，配置聚焦 7 项通过 |
| 角色与密码 | 角色、密码模块不存在；异常密码哈希路径补齐回归 | 单账号同时拥有三角色，密码策略和异常验证路径通过 |
| 审计 | 审计模块不存在；超深/超大/敏感 context 和非法摘要测试先失败 | 递归敏感字段拦截、规范摘要和 ORM 写入校验通过 |
| 会话与限流 | 会话服务不存在；非原子 Redis 计数和可变 TTL 测试先失败 | 原始令牌只进 Cookie，库内只存 SHA-256；Lua 原子计数、900 秒窗口和失败关闭通过 |
| 初始化与认证 | CLI/服务不存在；未知/停用账号时序测试先失败 | 第二账号拒绝、交互式密码、统一认证失败和 dummy Argon2 路径通过 |
| API 与日志 | 额外 `token` 字段、字符串/异常日志和嵌套敏感值测试先失败 | 同源写请求、稳定错误码、请求 ID 和结构化脱敏日志通过 |
| PostgreSQL 迁移 | 迁移缺失；JSON/JSONB 漂移、普通数据库 URL 和不安全库名测试先失败 | 四表、约束、索引、JSONB、不可变触发器和安全迁移 URL 通过 |
| 容器构建 | 原始 uv 复合标签返回 `not found`；test stage 缺少测试/迁移输入；容器全测首次为 `99 passed, 2 failed` | 精确 Python/uv 镜像和 test 输入契约通过；最终云端容器全测 `110 passed` |
| 终审加固 | 终审复现请求 ID 脱节、Compose 漏传认证配置、403 未审计和不可信 XFF 四项问题，聚焦测试为 `14 failed, 12 passed`；真实容器又复现 TTL 环境字符串被拒绝 | 请求审计共用响应 ID、能力拒绝审计、可信代理边界、Compose 固定网络和 TTL 严格解析通过；聚焦 `33 passed`、配置 `9 passed`、本机全量 `104 passed, 7 skipped` |

## 依赖版本与许可证

Python 依赖由 `backend/uv.lock` 锁定。2026-07-19 本地元数据复核的直接依赖如下：

| 依赖 | 版本 | 许可证声明 |
|---|---:|---|
| Alembic | 1.15.2 | MIT |
| boto3 | 1.38.23 | Apache-2.0 |
| Celery | 5.5.3 | BSD-3-Clause |
| FastAPI | 0.115.12 | MIT；包元数据未声明，按官方 LICENSE 复核 |
| psycopg | 3.2.6 | LGPL-3.0 |
| pwdlib | 0.3.0 | MIT；包元数据未声明，按官方 LICENSE 复核 |
| pydantic-settings | 2.9.1 | MIT |
| redis-py | 5.2.1 | MIT |
| SQLAlchemy | 2.0.40 | MIT |
| uvicorn | 0.34.2 | BSD-3-Clause |
| httpx / mypy / pytest / Ruff | 0.28.1 / 1.15.0 / 8.3.5 / 0.11.10 | BSD-3-Clause / MIT / MIT / MIT |

容器构建精确使用 `python:3.12.11-slim-bookworm` 和 `ghcr.io/astral-sh/uv:0.11.29`；修复方式遵循 [uv 官方 Docker 指南](https://docs.astral.sh/uv/guides/integration/docker/)。Python 使用 PSF License。PostgreSQL 16.9 使用 PostgreSQL License。

合规限制：`redis:7.4.2-alpine` 对应 Redis Community Edition 7.4，官方列明为 RSALv2 或 SSPLv1，二者都不是 OSI 批准的开源许可证。当前仅作为本项目自用基础设施，不在 Task 3 改依赖；若未来对外提供托管 Redis 能力、分发修改版或改变商业模式，必须先按 [Redis 官方许可证说明](https://redis.io/legal/licenses/) 做法律复核并重新批准技术选型。

## 2026-07-19 新鲜质量证据

### 本机后端

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `uv sync --frozen` | 0 | 锁文件一致，检查 60 个包 |
| `uv run ruff check .` | 0 | `All checks passed!` |
| `uv run mypy app` | 0 | 19 个源文件无问题 |
| `uv run pytest -q` | 0 | `104 passed, 7 skipped in 2.94s` |

7 个 skip 仅因本机未提供专用 `MIGRATION_TEST_DATABASE_URL`；相同 PostgreSQL 条件项已在隔离 PostgreSQL 16.9 中执行，不用跳过代替集成证据。

### 容器与 Compose

- 原始 `docker build --pull --target test` 退出码 1：`ghcr.io/astral-sh/uv:0.11.29-python3.12-bookworm-slim: not found`。
- 修复后 test 镜像构建退出码 0；构建解析到 `python:3.12.11-slim-bookworm` 与 `uv:0.11.29` 的固定内容摘要。
- 终审加固后的云端容器全量 pytest：`110 passed in 5.39s`，包含真实 PostgreSQL 迁移套件；随后修复 TTL 环境字符串解析并重建镜像，真实迁移、后端启动和 Caddy 冒烟均成功。
- 容器 Ruff 退出码 0；容器 mypy 退出码 0，19 个源文件无问题。
- 基础与测试覆盖两套 `docker compose ... config --quiet` 均退出码 0。
- 展开的 Compose 明确向后端传递 `APP_ENV`、`APP_ORIGIN`、`SESSION_TTL_SECONDS`、`SESSION_COOKIE_SECURE` 和 `TRUSTED_PROXY_CIDRS`；Caddy 固定地址为 `172.30.0.10`，网络为 `172.30.0.0/24`。
- 构建回归测试验证 test stage 含 `tests` 和被测 Dockerfile，基础层含 `alembic.ini` 与 `migrations`；生产镜像不复制测试目录。

### PostgreSQL 迁移往返

- Task 7 第二轮隔离 PostgreSQL 16.9：迁移套件 `12 passed in 1.37s`。
- `upgrade head → current → downgrade base → upgrade head → current` 全部退出码 0。
- 审计 `UPDATE` 和 `DELETE` 均被数据库触发器拒绝，失败事务回滚后原事件保持不变。
- 迁移测试只接受专用变量和库名中独立的 `test`/`verify` token，拒绝普通或生产样式数据库 URL 后才允许 upgrade/downgrade。

## API 与安全冒烟

冒烟使用云服务器上无端口暴露的临时 PostgreSQL 16.9 和 Redis 7.4.2 隔离网络。账号、密码和 Cookie 均在进程内随机生成，结果只记录状态码、字段名和 Cookie 属性，不记录其值。

| 检查 | 结果 |
|---|---|
| `GET /api/v1/health` | 200 |
| 无 Cookie `GET /api/v1/auth/me` | 401，`SESSION_INVALID` |
| 同源正确登录 | 204 |
| 登录 Cookie | `Path=/`、`HttpOnly`、`Secure`、`SameSite=Lax`；无 `Domain`、无 `Max-Age` |
| 登录后 `me` | 200；仅 `account_id`、`capabilities`、`email`、`roles`，无密码哈希、令牌摘要或原始令牌 |
| 跨 Origin 退出 | 403，`ORIGIN_REJECTED` |
| 同源退出 | 204 |
| 携已撤销 Cookie 再访问 `me` | 401，`SESSION_INVALID` |

### Caddy、可信代理与拒绝审计

- 隔离网络实测 Caddy 地址为 `172.30.0.10`，子网为 `172.30.0.0/24`；只有该 `/32` 直连对端可以提供 `X-Forwarded-For`。
- 多跳头按“最右侧有效地址”取值；缺失、格式无效或直连对端不可信时回退 `request.client.host`。Caddy 显式覆盖客户端自带的 XFF，避免伪造地址绕过限流。
- 固定客户端 `172.30.0.50` 经 Caddy 发送失败登录并伪造 XFF `198.51.100.99`，响应为 401，响应请求 ID 为 `smoke-login-denied-004`。
- Redis 三键按“真实客户端 / Caddy / 伪造 XFF”顺序返回 `"1", NULL, NULL`，证明限流没有锁住 Caddy 全局地址，也没有接受伪造头。
- PostgreSQL 审计返回同一请求 ID 和 `authentication.login_failed`；能力拒绝 403 的同 ID 审计由真实数据库接口测试覆盖。

本地 API 文档和公开健康检查已验证：`http://127.0.0.1:8000/docs` 返回 200；该预览未连接本机 PostgreSQL/Redis，不把文档可访问误称为本机登录链路可用。

## 敏感信息、反需求与范围扫描

- 工作树及全部 Git 历史中的私钥头、GitHub/OpenAI/AWS 高风险凭据模式：0 个匹配文件。
- 跟踪的 `.env`、数据库、日志、缓存、覆盖率、构建和浏览器测试运行产物：0 个；`.env.example` 只含公开无效示例值。
- `backend/app` 与 `backend/migrations` 中双人审批、JWT、refresh token、`localStorage`：0 个匹配。
- 测试中唯一 `requires_distinct_approver` 是“该属性不存在”的反向断言，不是实现开关。
- 未读取真实 `.env`、Token、Cookie、私钥、浏览器资料或业务数据。

## 两阶段独立审查

- Task 1 至 Task 7 均经过独立规格符合性和代码质量复审；所有 Critical、Important、P0/P1 问题已清零。
- Task 3 首轮终审发现 4 项 Important：HTTP 认证审计未复用响应请求 ID、Compose 未传递认证安全配置、403 能力拒绝未审计、Caddy 后端信任任意 XFF 导致限流共享代理地址。四项均已按失败测试修复。
- 修复后最终独立复审为 Ready：Critical 0、Important 0；唯一 Minor 是本验收提交摘要未覆盖全部加固范围，已在本记录“提交范围”中补全，不再遗留。

## 未完成项、云端声明与回滚限制

- 前端登录页未实现；当前前端仍是 Task 2 管理端壳，属于后续已批准工作，不作为 Task 3 完成项。
- 云服务器只用于 `/tmp` 隔离测试副本、临时容器和网络验证；没有生产部署、域名、TLS 或 Ozon/OpenAI/1688 外部操作。
- 验收结束后已删除四个 `ozon-task3-fix-*` 临时容器、`ozon-task3-fix-net` 网络、`ozon-content-factory-backend:task3-fix` 镜像和 `/tmp/ozon-task3-task8-fix` 副本；复查容器、网络、镜像和目录均无残留，本地上传归档也已删除。
- 正式部署前仍需建立非 root 部署账号、最小权限、防火墙、Swap/内存恢复、备份与密钥管理，并单独验收完整 Compose 栈。
- `172.30.0.0/24` 可能与云主机既有 Docker 网络、VPN 或宿主路由冲突。生产部署前必须先检查地址占用；若冲突，需要同时修改 Compose 子网、Caddy 固定 IP 和 `TRUSTED_PROXY_CIDRS`，不得只改其中一处。
- 应用回滚可回退到 Task 2 镜像；数据库 downgrade 只允许对已确认的空测试库执行。真实数据环境不得直接 downgrade；应先备份并采用前向修复迁移。
- 密码重置或安全缺陷处理必须撤销现有会话；审计事件不得更新或删除。
