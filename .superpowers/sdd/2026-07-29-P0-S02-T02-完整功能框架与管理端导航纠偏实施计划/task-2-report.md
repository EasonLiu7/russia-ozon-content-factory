# WP02 执行报告

## 交付结论

- 仅实施 `P0-S02-T02-WP02`：九容器联动导航、目录派生的四级信息架构、可信只读能力说明页、路径归属与独立路由权限契约。
- 目录事实仍由 `frontend/src/app/capabilityCatalog.data.json` 与 `frontend/src/app/capabilityCatalog.ts` 提供；本工作包未改动该真源。
- 工作包实施前基线：`9517eb82c6d8a89ebea610ce04af8f089b92bef1`。
- WP02 主实现提交：`8eaa1cdc4c4033d2a4c62948f709c39376a65a9d`。
- 本报告之后的窄范围复核修正单独提交，避免在同一提交中制造无法稳定自引用的 SHA。

## 修改文件

- `frontend/src/app/navigation.tsx`
- `frontend/src/app/navigation.test.ts`
- `frontend/src/app-shell/domainNavigation.ts`
- `frontend/src/app-shell/domainNavigation.test.ts`
- `frontend/src/app/AppShell.tsx`
- `frontend/src/app/AppShell.test.tsx`
- `frontend/src/app-shell/AppShell.test.tsx`
- `frontend/src/app-shell/CapabilityStatusPage.tsx`
- `frontend/src/app-shell/CapabilityStatusPage.test.tsx`
- `frontend/src/app/RequireCapability.tsx`
- `frontend/src/app/RequireCapability.test.tsx`
- `frontend/src/styles.css`
- `.superpowers/sdd/2026-07-29-P0-S02-T02-完整功能框架与管理端导航纠偏实施计划/task-2-report.md`

## RED 证据

先修改或新增 6 个定向测试文件，再运行：

```powershell
npm.cmd test -- --run src/app/navigation.test.ts src/app-shell/domainNavigation.test.ts src/app-shell/CapabilityStatusPage.test.tsx src/app/AppShell.test.tsx src/app-shell/AppShell.test.tsx src/app/RequireCapability.test.tsx --maxWorkers=1 --reporter=dot
```

结果退出码为 1：6 个测试文件共 37 项，14 项通过、23 项失败。失败集中证明旧实现仍存在以下差距：

- 顶部仍是 7 个手写业务域，不是目录真源中的 9 个容器。
- 左侧仍是手写的 10 个分组与旧入口 ID，未派生 16 个领域、30 个分组、164 个入口。
- 能力说明页把未知、AVAILABLE、CONTEXTUAL 入口都伪装成“规划中”。
- AppShell 尚未提供“顶部容器 → 领域 → 分组 → 入口”的四级层次。
- 路径归属、SKU 上下文与路由权限契约尚未完整覆盖批准规则。

## GREEN 证据

实现后以同一组定向测试复验：

```powershell
npm.cmd test -- --run src/app/navigation.test.ts src/app-shell/domainNavigation.test.ts src/app-shell/CapabilityStatusPage.test.tsx src/app/AppShell.test.tsx src/app-shell/AppShell.test.tsx src/app/RequireCapability.test.tsx --maxWorkers=1
```

结果退出码为 0：6 个测试文件全部通过，37/37 项测试通过。

## 关键选择

- 导航容器、领域、分组、入口、状态和说明事实全部由 `capabilityCatalog` 派生；图标与少量真实运行时访问规则保留为 UI/路由层映射，不复制产品目录事实。
- 只将 `owned-product-import` 解析为全局 AVAILABLE；三个 CONTEXTUAL 入口分别按商品上下文、双权限或实体入口规则 fail closed；160 个 PLANNED 入口始终指向只读能力说明页。
- `RequireCapability` 与菜单目录解耦，固定保护三个真实路由契约：导入需要 `import:create`，SKU 页面需要 `product:read` 与 `sku:configure`，组织账号与权限需要 `member:manage`。
- `CapabilityStatusPage` 只接受目录中的 PLANNED 入口。未知、AVAILABLE、CONTEXTUAL ID 均显示稳定的“未登记或不可作为规划页”只读状态，不伪装成规划能力。
- 旧规划深链若不再存在于批准目录中，会明确落入无效只读状态并归属 `workbench`，不会静默映射到错误容器。
- 现有组织设置、账单、组织空间前缀和 `/workspace/*` 兼容路由未删除；设置与账单刷新归属 `system-ecosystem`，但不冒充目录中的 AVAILABLE 能力。

## 最终验证

- 定向 Vitest：6 个文件、37/37 通过。
- `npm.cmd run lint`：退出码 0。
- `npm.cmd run build`：退出码 0；Vite 转换 3879 个模块并完成生产构建。
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/验证-任务编号与状态.ps1 -ProjectRoot .`：退出码 0，任务编号与状态一致性验证通过。
- `git diff --check`：退出码 0；仅有 Git 的 LF/CRLF 工作区提示，无空白错误。

任务书示例使用 `pnpm`，但仓库当前包管理器和脚本入口为 npm；首次直接调用 `pnpm exec` 在测试启动前因其自动安装阶段拒绝 esbuild 构建脚本而退出。本报告采用仓库原生的等价 npm 脚本完成测试、类型检查和生产构建，未保留 pnpm 生成文件。

## 范围与剩余边界

- 未修改后端、数据库、部署、DNS、Import 页面业务内容、表格主题或 WP03 文案。
- 未增加业务 API、业务写入按钮、假接口或假数据。
- 本工作包只完成信息架构和可信状态表达；PLANNED 入口仍不代表功能已经实现。
