---
stage_id: P0-S01
main_task_id: P0-S01-T08
status: 已验收
verified_at: 2026-07-27T11:00:31Z
accepted_at: 2026-07-27T13:55:47Z
risk_level: L3
executor: Codex
---

# P0-S01-T08 光序 ERP 中文管理端验证记录

## 1. 验证结论

T08 已完成用户业务验收。实现覆盖登录、ERP 导航、浏览器安全导入、任务列表与轮询、SKU 单项和批量配置、409 冲突恢复、实体级脱敏审计，以及真实 Chromium 到隔离 MinIO 的存储门禁。用户于 2026-07-27 明确回复“验收通过”，状态已迁移为“已验收”；当前仍没有合并、推送、部署生产域名或进入 T09。

## 2. 设计第 18 节映射

### 2.1 后端

| 设计要求 | 实现与证据 |
|---|---|
| 导入列表账号隔离、筛选、稳定游标、白名单投影 | `GET /api/v1/imports` 的 repository/service/router 与 `tests/imports/test_list_imports.py`；全量 pytest 覆盖 |
| 最新失败 request ID，非失败状态不回显 | 导入列表专项测试与前端安全恢复投影 |
| `audit:read`、actor 隔离、白名单动作、确定性空页 | audit repository/read service/router 与 `tests/audit/test_audit_api.py` |
| 重复内容身份拒绝，跨 SKU 复用同一 client id 合法 | canonicalization、导入、存储和 worker 回归；兼容普通历史摘要并对旧歧义记录失败关闭 |
| 浏览器签名不含 Content-Length，内部 HEAD 保持完整性 | 独立 public/internal S3 client；WP15 真实 PUT/HEAD 门禁 |
| 生产公开端点必须 HTTPS | Settings 生产安全校验及配置测试 |
| 既有模块全量非回归 | backend `808 passed, 93 skipped`；skip 单独分类，不计作通过 |

### 2.2 前端组件与状态

| 设计要求 | 实现与证据 |
|---|---|
| 登录保护、退出和会话失效清缓存 | LoginPage、RequireSession、AppProviders 全局失效处理与测试 |
| ERP 终局导航、规划中禁用、上下文入口 | 独立导航真源、能力失败关闭和响应式 AppShell |
| 文件匹配、重复歧义、大小/类型/摘要错误 | manifest、hashing、ImportUploadDrawer 测试 |
| 上传并发、过期恢复、中断 | uploadWorkflow 与真实存储过期/refresh 门禁 |
| 轮询隐藏暂停、终态停止、2 秒到 5 秒退避 | ImportListPage 单元测试及 Playwright Clock 浏览器验证 |
| SKU 草稿、数量规则、尺寸证据、批量和 409 | productionRules、ProductSkusPage、batchSubmission、ConflictResolutionDrawer |
| 审计分页与脱敏 | AuditDrawer 和两个实体入口集成测试 |
| reduced-motion | Magic UI 共享 hook、组件输出和窄视口浏览器计算样式 |

### 2.3 浏览器流程

- 受控 Chromium：登录→导入→成功任务→SKU→单项/批量→409→审计，`3 passed, 0 skipped`。
- 真实存储：Hostinger 唯一隔离 Compose 项目中，合同 `11 passed`、同版本真实 Chromium `5 passed, 0 skipped`。
- 真实存储覆盖：允许来源 PUT/confirm、错误来源拒绝、额外 header 拒绝、非覆盖、3 秒真实过期与 refresh、内部 HEAD 完整性冲突、地址栏/storage/应用控制台/附件泄漏防线。
- 清理：容器、网络、卷、测试镜像、本地和远端临时目录均为零残留；Docker Manager 项目为空。

## 3. 全量命令与结果

### 3.1 后端

```powershell
cd backend
uv lock --check
uv run ruff check .
uv run mypy app
uv run pytest -q -p no:cacheprovider -rs
uv run alembic heads
uv run alembic upgrade head --sql
```

结果：全部退出码 0；Ruff 与 mypy 无问题；`808 passed, 93 skipped`；Alembic 唯一 head 为 `0008_sku_production_configs`，离线升级链为 `0001..0008`。

93 项 skip 分类：

- 89 项需要显式隔离 PostgreSQL 测试库、精确身份和破坏性开关；
- 1 项需要固定 Compose MinIO；
- 3 项需要 Linux Bash。该 3 项已在 WP15 Hostinger Linux 门禁实际通过；PostgreSQL/MinIO 既有范围由 T05/T07 与 WP15 隔离证据覆盖，本任务未修改迁移。

### 3.2 前端

```powershell
cd frontend
npm ci --no-audit
npm audit --offline --audit-level=high
npm test -- --run --maxWorkers=1
npm run lint
npm run build
$env:PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH='C:\Program Files\Google\Chrome\Application\chrome.exe'
npm run test:e2e -- --grep-invert '@real-storage'
```

结果：锁定依赖干净安装；离线 high 审计 0；Vitest `194 passed`；类型检查、生产构建通过；受控 Chromium `3 passed, 0 skipped`。受控流程使用本机 Chrome 回退；真实存储门禁没有复用该浏览器，而是在隔离环境安装与 `@playwright/test@1.62.0` 同版本 Chromium。

用户验收后的分支收尾首轮全量测试暴露两项 SKU 复杂交互测试分别贴近 30 秒与 5 秒上限，并在整套串行运行中超时；单文件复现 `12 passed` 且耗时分别为 29.33 秒与 4.87 秒，确认是测试预算缺乏资源争用余量而非业务断言回归。仅将这两项测试预算调整为 60 秒与 10 秒后，重新运行全套得到 `194 passed`；未修改生产逻辑或全局超时。

React Router 仍固定 `7.18.1`。公开公告的 high 只影响不稳定 RSC 路径；本项目由 Vite SPA、DOM Router 和禁止 RSC/Framework Server API 的门禁约束。该判断不表述为在线 npm audit 为 0。

### 3.3 构建预算

分包前生产入口为 `1,360.02 kB`（gzip `439.37 kB`）。WP16 先新增不可抬高的 500 KiB 入口强制预算并取得 RED：入口 `1,356,688 bytes`，构建按预期失败。随后把登录、导入和 SKU 页面改为真实动态路由分包，并只对 React、Motion、Lucide 建立无循环的稳定 vendor 分组。

最终所有 JS chunk 均低于 500 KiB：入口 `12.32 kB`，最大 chunk `334.67 kB`，构建无超限或循环分包警告。预算插件将继续阻止入口回退。

### 3.4 治理与差异

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/验证-任务编号与状态.ps1 -ProjectRoot .
powershell -NoProfile -ExecutionPolicy Bypass -File tests/governance/验证-任务编号与状态.Tests.ps1
git diff --check
git status --short
```

结果：治理验证与 17 项回归通过；差异检查通过。状态链严格为 `实施中 -> 已实施待验证 -> 已验证待验收`。

## 4. 本机同源预览

- 地址：`http://127.0.0.1:8080`
- 根入口：`/` 经既有会话与能力守卫进入 `/imports`；未登录时返回登录页，不再落入站内 404。
- 绑定：仅 `127.0.0.1`，无公网监听。
- 组成：当前生产构建前端＋真实 FastAPI 路由＋内存 SQLite＋合成账号、导入、商品、SKU 和审计数据；对象上传使用仅存在于忽略目录和当前进程内的合成存储适配器。
- 实际 HTTP 冒烟：健康、登录、会话、导入列表、SKU 列表、单项保存、批量保存、陈旧版本 409 和审计读取均通过；响应负向扫描不含对象 key、预签名参数或幂等键。
- 预览不连接生产 PostgreSQL、Redis、MinIO、OpenAI、1688 或 Ozon，不产生生产外部写入。真实对象存储链路的权威证据仍是 WP15 隔离门禁，预览合成适配器不替代该证据。

## 5. 批准计划与实际执行偏差

| 工作包 | 实际变化 | 原因 | 影响与验证 | 遗留债务 |
|---|---|---|---|---|
| WP01 | 保留 Router 7.18.1；使用离线审计和公开公告适用性；补 `main.tsx`；重放有效 RED | RSC 公告不适用 DOM SPA；在线审计会外发私库依赖清单；样式入口原计划漏列 | DOM Router 测试、lint/build 通过 | 若未来引入 RSC 必须重新安全评估 |
| WP02 | 增加认证生产 Settings 安全夹具 | 新公开 S3 端点生产校验触发既有夹具 | 不放宽生产 HTTPS 约束；后端全量通过 | 无 |
| WP03 | 内容身份条件投影、普通历史摘要兼容、旧歧义 worker/catalog/幂等重放失败关闭 | 防止同摘要不同类型碰撞，同时不破坏正常历史摘要 | 后端全量与专项回归通过 | 未来一物多角色需新契约版本 |
| WP06 | 移除 MutationCache 密码，增加全局会话失效处理 | 独立审查发现凭据生命周期和业务 API 401 缺口 | 密码清空、并发去重、私有缓存清理均有测试 | 无 |
| WP07 | 精确 MIT 版权、共享媒体 hook、移动导航状态同源 | 许可证与无障碍主审修复 | Magic UI 组件、reduced-motion、窄视口均验证 | 无 |
| WP08 | 补嵌套必填预检，AbortSignal 真正中断 FileReader | 原预检和取消不足以覆盖真实读文件 | 51 项清单测试及取消集成通过 | 仍按规格阻止超过 200 文件 |
| WP09 | 409/412/耗尽 5xx 作为歧义并权威确认；全部写前检查取消；收紧状态类型 | 防止重复副作用和不确定结果误报失败 | 编排测试、受控和真实浏览器门禁通过 | 无 |
| WP10 | 新增真实 list API 文件；测试环境 shim；原子游标；保持 5 秒退避；直接路由能力守卫 | 页面接入和独立审查发现双击、可见性与直达越权缺口 | 单元与浏览器轮询、403 能力路径通过 | 无 |
| WP11 | Data Router 草稿保护；中文穷尽映射；500 SKU 专项超时 | 刷新/POP/程序导航都需真实拦截；压力测试受资源争用 | 路由/草稿/500 SKU 测试通过 | 大页面测试仍约 60 秒 |
| WP12 | 真实 HTTP 边界、歧义原键重放、写身份锁、累计失败重试、稳定组号水位、最新草稿快照 | 四轮主审关闭静默覆盖、组号复用和清错草稿风险 | 单线程全量及受控 E2E 通过 | 无 |
| WP13 | 两个实体入口集成测试；处理 Ant 测试 ID 的 jsdom 假冲突 | 防止实体 ID 误用 | 真实查询参数和可见抽屉标题通过 | 后页失败仍可回上一页，缺少专门提示 |
| WP14 | 系统 Chrome 回退；活动轮询与真实 reduced-motion 输出；补导入动作浏览器覆盖 | 锁定 Chromium 本机下载超时；初版空列表未证明活动轮询 | `3 passed, 0 skipped` | 受控门禁仍依赖显式 Chrome 路径 |
| WP15 | Hostinger 隔离 Bash 入口；精确 Caddy CORS 回退；同版 Chromium 临时镜像；递归控制台序列化；失败清理强制非零 | 本机无 Docker、VPS 无 PowerShell、固定 MinIO CORS API 不实现、官方镜像标签不存在 | 合同 11、真实 Chromium 5、零残留 | 未来升级 MinIO 后复核原生 CORS |
| WP16 | 补 `@real-storage` 标签；真实路由/vendor 分包与 500 KiB 预算；修正浏览器标签旧品牌；本机 8080 合成同源预览；补固定根入口 | 原受控命令误收集真实存储项目；入口 1.36 MB；质量审查发现 HTML 标题仍残留旧产品名；本机无 Docker/数据库服务；最终验收复核发现 `/` 会落入站内 404 | 受控 E2E 精确 3/3 并锁定“光序 ERP”标题；入口 12.32 kB；根入口回归测试与预览现场复核通过 | 预览是合成数据，不是生产部署 |

## 6. 安全、范围与回滚

- 未新增数据库迁移；Alembic head 仍为 `0008`。
- 未引入多租户、多店铺、OpenAI、1688 登录、Ozon 写入或未来 ERP 空页面。
- 未把预签名 URL、对象 key、凭据、真实清单或素材写入 Git 和验证记录。
- 业务实现可按提交边界回滚；已确认快照和对象不因应用回滚被删除。
- 真实存储门禁临时基础设施已清理；本机预览可通过停止其独立进程立即撤销。

## 7. 用户验收

用户已在 `http://127.0.0.1:8080` 完成业务验收，并于 2026-07-27 明确回复“验收通过”。T08 状态已迁移为“已验收”；分支集成、推送和 T09 启动仍按独立门禁处理。
