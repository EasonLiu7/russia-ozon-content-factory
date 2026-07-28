# P0-S02-T02-WP03 实施报告

## 范围与结果

- WP03 主实现提交：`6012d03d8b3bf9a8c841bad55e53e0794a60d501`。
- 仅修改前端导入页面、导入抽屉、Ant Design 主题、管理端/预发布 E2E 文案和管理端 API fixture；未修改后端、schema、数据库、部署或能力目录。
- `/imports` 的用户可见定位统一为“自有商品导入”，明确与“采集任务”分离；保留既有 `imports` API、审计动作和数据字段契约。
- 列表只显示真实 API 字段：自有商品及来源商品编号、短任务编号（可复制完整 ID）、状态、SKU、素材、创建/最近更新时间、脱敏异常恢复信息和可用操作。
- SKU 成功链接优先沿当前组织/业务空间路径生成；无组织上下文的单元测试安全回退至旧 `/workspace` 路径。
- ThemeConfig 全部改用可计算实色；Table 固定浅色表头、可读表头文字、浅珊瑚 hover 与边框色。未使用 `!important` 或表格 CSS 覆盖。
- E2E `/auth/me` fixture 补齐默认组织、组织、业务空间，并拒绝所有缺少或不匹配 `X-Organization-ID`、`X-Business-Space-ID` 的受保护业务请求。

## TDD 证据

### RED

1. 定向 Vitest 在实现前失败：`theme.test.ts` 报告 ThemeConfig 仍包含 `var(...)`；抽屉测试报告找不到“选择商品清单 JSON”，证明旧文案仍在。
2. 受控浏览器回退组织 fixture 后，管理端登录无法出现“自有商品导入”标题，证明缺少组织/业务空间会阻断受保护页。
3. 受控回退 `Table.headerBg` 至黑色后，浏览器断言失败：期望 `rgb(243, 246, 248)`，实际 `rgb(0, 0, 0)`。

### GREEN

- `npm.cmd exec -- vitest run src/features/imports/ImportListPage.test.tsx src/features/imports/ImportUploadDrawer.test.tsx src/app/theme.test.ts`
  - 3 个测试文件、12 项测试通过。
- `$env:PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH='C:\Program Files\Google\Chrome\Application\chrome.exe'; npm.cmd run test:e2e -- e2e/management-flow.spec.ts --project=desktop-chromium`
  - 3/3 通过；覆盖自有商品导入→SKU 配置→审计、九顶部容器联动与组织上下文、隐藏/恢复轮询。
  - 浏览器计算样式断言表头为 `rgb(243, 246, 248)`、文字为 `rgb(38, 53, 74)`、普通行非黑色、hover 为 `rgb(255, 244, 239)`。

## 最终验证

- `npm.cmd run lint`：通过。
- `npm.cmd run build`：通过，Vite 构建 3879 个模块。
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/验证-任务编号与状态.ps1 -ProjectRoot .`：通过。
- `git diff --check`：通过。

## 已知限制

- 未执行 `@staging` 写入测试；本工作包仅同步其可访问名称，符合 WP03 边界。
- Playwright 缓存 Chromium 缺失，管理端回归显式使用本机 Chrome 可执行文件；测试本身仍采用本地 Vite 服务和受控 API fixture。
