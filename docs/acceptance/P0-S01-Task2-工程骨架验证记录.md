# P0-S01 Task 2 工程骨架验证记录

## 验证范围

本记录只证明 Task 2“创建独立私库与可重复工程骨架”完成，不证明账号权限、存储、商品导入、SKU 配置或 Ozon 交付功能完成。

## TDD 证据

### 后端

- RED：`uv run pytest -q` 因 `ModuleNotFoundError: No module named 'app'` 失败，证明测试在生产应用创建前运行。
- GREEN：实现最小 `GET /api/v1/health` 后，`1 passed`；响应精确为 `{"status":"ok","service":"ozon-content-factory"}`。

### 前端

- RED：`npm test -- --run` 因无法解析 `./App` 失败，证明测试在页面实现前运行。
- GREEN：实现最小页面后，标题和“资料导入”链接测试 `1 passed`。

## 2026-07-18 最终技术验证

| 检查 | 结果 |
|---|---|
| `uv sync --frozen` | 通过，锁定 55 个包 |
| `uv run ruff check .` | 通过，`All checks passed!` |
| `uv run mypy app` | 通过，2 个源文件无问题 |
| `uv run pytest -q` | 通过，1 个测试 |
| `npm test -- --run` | 通过，1 个测试 |
| `npm run lint` | 通过 |
| `npm run build` | 通过，Vite 生产构建完成 |
| Compose 基础配置解析 | 云服务器退出码 0，未拉取或启动服务 |
| Compose 测试覆盖配置解析 | 云服务器退出码 0，未拉取或启动服务 |
| 浏览器渲染 | `http://127.0.0.1:5173/` 返回唯一可见标题和“资料导入”链接 |
| 浏览器控制台 | 0 条 warning/error |
| `git diff --check` | 通过 |
| 高风险凭据模式扫描 | 通过，0 个匹配文件 |

## 独立审查

- 首轮发现应用镜像身份未显式版本化、前端 Docker 构建上下文未隔离两个 Important 问题。
- 修复提交 `72cd3e9` 增加版本化镜像身份和前后端 `.dockerignore`。
- 复审结论：Spec compliant；Critical 0、Important 0、Minor 0；Task quality Approved。

## 云服务器边界

验证只上传 `compose.yaml`、`compose.test.yaml` 和无效 `.env.example` 到随机 `/tmp` 目录。没有上传源码、私钥、真实密钥或 `.env`，没有执行 `pull`、`build`、`up` 或启动服务，临时目录已清理。

## 未完成项

- 尚未启动完整容器栈。
- 尚未执行数据库迁移。
- 尚未建立账号、权限、审计、存储和业务模块。
- 正式部署前需要单独批准非 root 部署账号、服务器防火墙、Swap/恢复策略、域名和 TLS。
