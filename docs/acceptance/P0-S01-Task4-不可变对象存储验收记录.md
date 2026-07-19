# P0-S01 Task 4 不可变对象存储验收记录

## 验收状态与边界

Task 4 当前状态为“已实施待用户验收”。本记录证明不可变图片上传、存储完整性验证、四条认证 API、生命周期恢复和 7 天精确清理已经形成可重复证据；不代表生产部署完成，不代表最终对象存储供应商、备份或恢复方案已批准，也不代表商品、快照、SKU、前端页面或 Ozon/OpenAI 功能已经实现。

实现提交范围为 `c10be11..26539f3`，父提交 `2bd2b5a` 是 Task 4 起点。关键清理修正提交为 `f385c30`、`bd6d6fe`、`26539f3`。所有分项最终独立审查均无 Critical/Important 问题；Task 7 最终审查为 0 issues。

## 需求到实现映射

| 已批准要求 | 实现与证据 |
|---|---|
| JPEG/PNG/WebP 私有直传 | v1.1 契约、内容寻址对象键、短期 Signature V4 预签名 URL |
| SHA-256 与不可覆盖 | 服务端 checksum、长度和 MIME 校验；`If-None-Match: *`；重复 PUT 返回 412 |
| 批次与逐项恢复 | 创建、查询、重签、确认四路由；每项独立状态；唯一严格 `EXPIRED -> OPEN` 恢复边 |
| 认证、能力和所有权隐藏 | Cookie 会话、Origin、`import:create`/`import:confirm`、非本人统一 404、拒绝审计 |
| 7 天未确认对象清理 | 精确对象键、小批量、5 分钟租约、UUID fencing token、最多 3 次、`SKIP LOCKED` |
| 崩溃与并发恢复 | batch→item 统一锁序、陈旧租约重领、旧 token 写回失效、单项结果事务失败隔离 |
| 配额释放 | 按 `upload_items` 实际状态计费，仅 `CONFIRMED` 和 `CLEANED` 释放未确认配额 |
| 不泄露敏感值 | URL、签名查询、凭据和原始存储异常不进入数据库、审计或稳定错误响应 |

## 分项历史证据

| 计划任务 | 最终证据 |
|---|---|
| Task 1 契约与纯函数 | focused `39/39`；full `134/134` |
| Task 2 持久化与迁移 | 隔离 PostgreSQL 16.9 migration `5/5`；`base -> head -> base -> head` |
| Task 3 S3/MinIO 能力 | 固定 MinIO capability `3/3`；checksum、重复写 412、篡改拒绝、私有桶和精确清理 |
| Task 4 创建、幂等与配额 | 隔离 PostgreSQL concurrency `9/9` |
| Task 5 生命周期 | local `214/214`；cloud lifecycle `22/22`；用户批准唯一 `EXPIRED -> OPEN` |
| Task 6 API 与事务 | API `44/44`、auth-focused `146/146`、full `258/258`；11 个稳定错误码在 4 个端点一致映射；最终独立审查 clean |
| Task 7 精确清理 | local full `276/276`，23 个条件集成项跳过；旧 `f385c30` 负向对照 exit 1；当前 `26539f3` migration/cleanup/quota `18/18`；PostgreSQL digest（缩写）`sha256:7c688148…04b1fb7`；最终审查 0 issues |

## 2026-07-20 本机新鲜回归

| 检查 | 退出码 | 真实结果 |
|---|---:|---|
| `.venv\\Scripts\\python.exe -m pytest -q -rs` | 0 | 提交前复跑 `276 passed, 23 skipped in 6.08s`；两个 warning 仅为既有 `.pytest_cache` ACL 不可写 |
| `RUFF_NO_CACHE=true .venv\\Scripts\\ruff.exe check .` | 0 | `All checks passed!`；禁用缓存是因为既有 `.ruff_cache` ACL 不可写 |
| `.venv\\Scripts\\mypy.exe app` | 0 | 29 个源文件无问题 |
| `.venv\\Scripts\\storage-cleanup.exe --help` | 0 | 显示一次性命令和 `--batch-size`，范围说明为 1–100 |
| OpenAPI 静态与 TestClient 观察 | 0 | 四条 storage 路由全部存在；`/api/v1/health`、`/docs`、`/openapi.json` 均为 200 |
| `git diff --exit-code -- backend/uv.lock` | 0 | Task 8 未修改锁文件 |
| 云端固定 uv 0.11.29 `uv lock --check` | 0 | `Resolved 67 packages in 1ms`、`UV_LOCK_CHECK=PASS` |

本机 PATH 中没有 `uv` 和 Docker 命令，因此本轮不能在当前电脑直接执行对应命令；没有把本机“命令不存在”写成通过。主控随后使用项目 backend test 镜像和固定 uv 0.11.29 完成 `uv lock --check`，并在隔离云环境完成 Compose 与端到端路径验证。

23 个 skip 只对应需要专用 PostgreSQL 或 MinIO 的条件集成测试，不能按本机通过计数。相应能力已由上表各分项和下节最终组合云端证据覆盖。

## 占位符与范围扫描

`TODO|TBD|FIXME|待补充|稍后实现|...` 扫描没有发现生产待办实现。命中项逐类判定如下：

- Python 中 `...` 均为 Protocol/Callable 类型接口或 tuple 类型语法，是合法实现；
- PostgreSQL 测试中的 `INSERT ...` 是脱敏 SQL 日志断言，不是省略代码；
- 设计和计划中的 `...` 是历史接口示例、扫描命令自身或历史 Compose 命令表述；
- `待补充` 只出现在历史门禁扫描命令中。

本 Task 没有生产代码占位符，也没有机械删除合法历史或 Python 语法。

## 清理 CLI 路径纠错

实际入口为 `app/storage_cleanup_cli.py`，`backend/pyproject.toml` 注册 `storage-cleanup = "app.storage_cleanup_cli:main"`。早期计划写过 `app/cli/storage_cleanup.py`，实施没有迁移或覆盖现有 `app/cli.py`；验收与运行真源以实际入口为准。

## 云端隔离与清理声明

历史云端验证只使用随机 `/tmp`、专用 PostgreSQL/MinIO 资源、无宿主机 published MinIO 端口和合成数据；未读取生产密钥或真实商品资料。Task 7 验证结束后已核对临时目录、容器、网络、镜像和本地归档无残留。

## Task 8 最终隔离云端组合证据

主控使用提交 `26539f3`、随机 `/tmp`、专用 PostgreSQL 和无宿主机 published port 的固定 MinIO 完成以下新鲜验证：

- 基础与测试覆盖两套 `docker compose ... config --quiet` 均通过；MinIO 无 `ports`，测试 PostgreSQL 只绑定 `127.0.0.1`，测试数据库名含独立 `_test` token。
- 固定 MinIO 镜像 digest（缩写）为 `a1ea29…b015e`；真实 PostgreSQL＋MinIO 合成端到端测试 `1 passed in 2.20s`。
- 三张合成 JPEG/PNG/WebP 均按服务端签名头上传；等长篡改内容被 checksum 拒绝，正确 PUT 成功，同键重复 PUT 返回 412。
- 确认、查询成功；已确认项目 refresh 不返回新 URL；其他账号查询同一批次按 404 隐藏所有权。
- 模拟 7 日到期后只按数据库精确 key 删除未确认对象，confirmed 对象仍保留；审计中无预签名 URL。
- `/api/v1/health`、`/docs`、`/openapi.json` 可观察，OpenAPI 包含四条 storage 路由。
- 项目 backend test 镜像内固定 uv 0.11.29 执行 `uv lock --check`，输出 `Resolved 67 packages in 1ms`、`UV_LOCK_CHECK=PASS`，退出码 0。
- 验证结束后精确核对随机 `/tmp`、临时容器、网络、后端测试镜像和本地临时文件均已清理；本轮首次拉取的 MinIO 镜像也已删除。

补充锁文件门禁使用的随机 `/tmp`、临时测试镜像和首次拉取的独立 uv 镜像也已删除。

该验证只使用合成图片和隔离资源，没有生产部署、真实商品数据、生产密钥或公网 MinIO 端口。

## 开放风险与上线门禁

- MinIO 与应用处于同一 VPS、同一磁盘和同一故障域，不是最终耐久性方案。
- 正式部署前必须重新批准对象存储供应商、异地备份、恢复演练、保留策略和生产密钥配置。
- 当前 VPS 的 root SSH、Swap、磁盘容量、域名、TLS 和监控仍属于部署阶段门禁。
- 生产已有数据时禁止直接执行迁移降级；必须先备份并采用经批准的前向修复或恢复方案。

## 验收结论

Task 4 已完成实现、分项证据和最终隔离云端组合验证，当前仍为“待用户书面验收”。独立收口审查和用户书面确认完成前，不进入 Task 5、不推送远端、不部署生产。
