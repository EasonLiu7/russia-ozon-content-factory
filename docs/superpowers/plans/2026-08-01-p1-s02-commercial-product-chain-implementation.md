---
type: implementation-plan
stage_id: P1-S02
main_task_id: P1-S02-T07
status: 已验证待验收
parent_plan: docs/superpowers/plans/2026-07-31-P1-S02-商品主数据与刊登准备阶段计划.md
---

# P1-S02 商用级商品生产链实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 P1-S02 从多个同质技术页面重构为可批量运营、自动流转、异常可恢复的商用级商品生产链。

**Architecture:** 后端建立面向运营工作台的商品生产读模型和幂等批量命令，前端以统一商品身份、生产阶段和异常摘要驱动高密度工作台。专业中心复用读模型，但分别提供货源矩阵、结构化属性、内容资产、成本瀑布、异常队列和刊登预检，不再复用万能页面。

**Tech Stack:** FastAPI、SQLAlchemy、Pydantic、PostgreSQL、React 19、TypeScript、TanStack Query、Ant Design 6、Vitest、Pytest、Playwright。

**执行状态（2026-08-01）：** Task 1–7 已实施并通过集中验证门禁。下方明细复选框保留最初执行配方，当前状态真源以 `Codex必读/06-当前阶段实施真源.md` 为准，最终业务验收仍由用户完成。

## Global Constraints

- P1-S02 不启用任何 Ozon 生产写入。
- P1-S02-T01 至 T07 在用户最终业务验收前保持“已验证待验收”。
- 商品事实、内容、图片、定价和商品包版本不得被静默覆盖。
- 所有查询与命令必须实施后端组织隔离和权限校验。
- UI 主要适配 1280、1440、1920 桌面宽度；移动端至少支持查看、审批和异常处理。
- 不以路由、按钮、接口存在或测试数量代替产品完成度。

---

### P1-S02-T07-WP06：商品生产读模型与统一商品身份

**Files:**
- Modify: `backend/app/modules/merchandising/schemas.py`
- Modify: `backend/app/modules/merchandising/router.py`
- Modify: `backend/tests/merchandising/test_api.py`
- Modify: `frontend/src/features/merchandising/api.ts`
- Create: `frontend/src/features/merchandising/ProductIdentity.tsx`
- Create: `frontend/src/features/merchandising/ProductIdentity.test.tsx`

**Interfaces:**
- Produces: `ProductProductionSummary`，包含 `identity`、`stage`、`blockers`、`next_action`、`metrics`、`assignee`。
- Produces: `ProductIdentity` React 组件，在所有商品相关页面统一呈现主图、名称、SPU、SKU 和来源。

- [ ] 写后端失败测试：商品列表必须返回主图、安全缩略图、来源标题、SKU 摘要、阶段、阻断和下一动作。
- [ ] 运行 `uv run pytest backend/tests/merchandising/test_api.py -k production_summary -q`，确认因字段缺失失败。
- [ ] 实现服务端生产摘要装配；没有图片时返回明确占位状态，不伪造图片。
- [ ] 重跑后端定向测试并确认通过。
- [ ] 写前端失败测试：有图显示缩略图，无图显示可辨识占位；必须显示商品名、SPU 与 SKU 摘要。
- [ ] 运行 `npm test -- ProductIdentity.test.tsx --run`，确认组件缺失导致失败。
- [ ] 实现 `ProductIdentity` 并重跑测试。

### P1-S02-T07-WP07：高密度商品自动化生产工作台

**Files:**
- Replace: `frontend/src/features/merchandising/ProductWorkbenchPage.tsx`
- Modify: `frontend/src/features/merchandising/ProductWorkbenchPage.test.tsx`
- Create: `frontend/src/features/merchandising/ProductionQueueTabs.tsx`
- Create: `frontend/src/features/merchandising/ProductProductionPanel.tsx`
- Create: `frontend/src/features/merchandising/ProductionStageRail.tsx`
- Create: `frontend/src/features/merchandising/productWorkbench.css`

**Interfaces:**
- Consumes: `ProductProductionSummary`、`ProductIdentity`。
- Produces: 商品队列筛选、批量选择、持续选中状态、同页生产面板和下一动作。

- [ ] 写失败测试：工作台必须提供异常队列、商品主图、批量选择、阶段状态和同页作业面板，不显示旧步骤跳转器。
- [ ] 运行定向 Vitest，确认旧页面不满足预期。
- [ ] 实现顶部队列、服务器查询状态、列表列配置和商品选择。
- [ ] 实现同页连续作业面板，禁止默认选择第一件商品执行危险动作。
- [ ] 实现 1280/1440/1920 自适应布局和移动端只读/审批降级。
- [ ] 重跑工作台测试、类型检查和构建。

### P1-S02-T07-WP08：幂等批量命令与任务结果

**Files:**
- Modify: `backend/app/modules/merchandising/models.py`
- Modify: `backend/app/modules/merchandising/schemas.py`
- Modify: `backend/app/modules/merchandising/router.py`
- Create: `backend/migrations/versions/0019_product_production_jobs.py`
- Create: `backend/tests/merchandising/test_production_jobs.py`
- Modify: `frontend/src/features/merchandising/api.ts`
- Create: `frontend/src/features/merchandising/BatchActionBar.tsx`

**Interfaces:**
- Produces: `POST /api/v1/merchandising/production/jobs` 与逐项 `ProductionJobItemResult`。
- Supports: 分配负责人、类目推荐、内容生成、利润试算、提交审核和 Dry-run 的任务请求；未实现的真实执行器必须返回明确不可执行状态，不能伪成功。

- [ ] 写失败测试覆盖幂等键、跨组织拒绝、部分失败、重复提交和逐项结果。
- [ ] 运行定向 Pytest，确认模型和接口缺失。
- [ ] 建立迁移、任务状态机、权限和审计字段。
- [ ] 实现批量命令 API 和前端批量操作栏。
- [ ] 重跑迁移、接口和组件测试。

### P1-S02-T07-WP09：货源矩阵与类目属性专业中心

**Files:**
- Create: `frontend/src/features/merchandising/SourceMatrixPage.tsx`
- Create: `frontend/src/features/merchandising/CategoryMappingCenterPage.tsx`
- Create: `frontend/src/features/merchandising/AttributeFieldRenderer.tsx`
- Create: `frontend/src/features/merchandising/SourceMatrixPage.test.tsx`
- Create: `frontend/src/features/merchandising/CategoryMappingCenterPage.test.tsx`
- Modify: `frontend/src/app/AppRoutes.tsx`
- Modify: `backend/app/modules/merchandising/router.py`
- Modify: `backend/tests/merchandising/test_api.py`

**Interfaces:**
- Consumes: 商品生产读模型与真实 Ozon 属性契约。
- Produces: 主备货源横向比较、来源差异决策、类目搜索/推荐和结构化属性编辑。

- [ ] 写失败测试证明货源页必须显示主备比较字段，类目页不得暴露 JSON 编辑器。
- [ ] 实现货源矩阵、差异版本与主备切换交互。
- [ ] 实现类目树/搜索、推荐置信度和契约驱动字段控件。
- [ ] 验证缺失必填属性会阻断并可从字段直接修复。

### P1-S02-T07-WP10：内容 AI 与定价利润专业中心

**Files:**
- Modify: `frontend/src/features/content/ContentStudioPage.tsx`
- Modify: `frontend/src/features/images/ImageStudioPage.tsx`
- Create: `frontend/src/features/merchandising/PricingCenterPage.tsx`
- Create: `frontend/src/features/merchandising/CostWaterfall.tsx`
- Modify: `frontend/src/app/AppRoutes.tsx`
- Modify: related frontend tests

**Interfaces:**
- Produces: 商品上下文中的内容版本对比、图片画廊、失败恢复、SKU 成本瀑布、批量试算和低利润队列。

- [ ] 写失败测试覆盖商品身份、版本比较、失败重试、成本拆解和低利润阻断。
- [ ] 重构内容与图片为商品上下文生产画布。
- [ ] 实现成本瀑布、费率模板、敏感性结果与批量试算。
- [ ] 验证 AI 超时、余额不足和供应商错误进入可恢复队列。

### P1-S02-T07-WP11：质量异常与刊登预检专业中心

**Files:**
- Create: `frontend/src/features/merchandising/QualityExceptionCenterPage.tsx`
- Create: `frontend/src/features/merchandising/PublicationCenterPage.tsx`
- Modify: `frontend/src/app/AppRoutes.tsx`
- Modify: related frontend and backend tests

**Interfaces:**
- Produces: 聚合异常队列、负责人/恢复动作、商品包预览、审核冻结、过期提示和字段级 Dry-run。

- [ ] 写失败测试覆盖异常聚合、直接修复入口、冻结版本、上游变化过期和零 Ozon 写入。
- [ ] 实现质量异常中心与刊登预检中心。
- [ ] 验证冻结后不可变、上游变化自动过期、Dry-run 字段结果可定位。

### P1-S02-T07-WP12：导航状态、集中验证与公网交付

**Files:**
- Modify: `frontend/src/app/capabilityCatalog.data.json`
- Modify: `frontend/e2e/p1-s02-commercial-flow.spec.ts`
- Modify: `Codex必读/06-当前阶段实施真源.md`
- Modify: `Codex必读/task-registry.yaml`
- Modify: release and deployment records

**Interfaces:**
- Produces: 官网可达的商用工作台和专业中心，固定 Git SHA 部署结果。

- [ ] 写/更新 E2E：从官网导航进入，完成真实 1688 与自有供应链两条路径、异常恢复、冻结和 Dry-run。
- [ ] 验证商品可辨识、批量操作、刷新持久化、权限拒绝、并发冲突和跨组织隔离。
- [ ] 运行后端全量、前端全量、lint、build 和 Playwright。
- [ ] 失败则修复并重新执行完整集中测试。
- [ ] 仅在全部门禁通过后更新入口状态、合并、部署固定 SHA，并从官网导航执行线上冒烟。
