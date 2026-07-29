# 光序 ERP（当前业务空间：俄罗斯 / Ozon）

> T09 与 P0-S01 已通过用户验收，Hostinger 隔离预发布基线继续保留。
> P0-S02 正在建立商业化 SaaS、多租户与 `yesri.fun` 公网验收入口；当前不收费、
> 不开放自由注册、不执行 AI 或 Ozon 生产写入。

光序 ERP 面向跨境电商自动化运营，终局覆盖采集、定价、AI 生图、属性填充、多店铺上传与多店铺管理。当前首个业务空间聚焦俄罗斯 / Ozon，把用户有权使用的 1688 中文商品资料转换为可审核、可追溯、可批量交付的商品内容；当前阶段仍不提供国家或平台切换。

## 当前状态

- 风险等级：L3
- 总体设计：已批准
- 当前阶段：`P0-S02 商业化 SaaS 与公网优先协作底座`
- 当前门禁：`P0-S02-T01` 实施中，最终验收由用户执行
- 当前执行分支：`codex/p0-s02-t01`
- GitHub Private 仓库：[`EasonLiu7/russia-ozon-content-factory`](https://github.com/EasonLiu7/russia-ozon-content-factory)，已核验为 `PRIVATE`

当前仓库已经具备 FastAPI 健康与认证接口、单账号权限和不可变审计、不可变对象存储、商品快照与 SKU 数据模型、幂等导入 API、PostgreSQL 事务发件箱、Celery Worker/Beat 有限重试与崩溃恢复、SKU 制作选择与七类图片数量配置 API，以及“光序 ERP”中文管理端。管理端可完成登录、清单与素材上传、导入跟踪、SKU 单项/批量配置、409 冲突恢复和实体级脱敏审计；T08 仍不包含真实图片任务、OpenAI 或 Ozon 写入。

P0-S02 进一步增加公开官网与终局 ERP 外壳、邀请制登录、组织与业务空间上下文、
跨组织 API／异步任务／对象存储隔离、会员／AI／存储三套独立只读账本投影，以及
固定 Git SHA 的 `beta`、`preview`、`app`、`ops` 四通道公网部署合同。

## P0 交付路线

1. 接收 Codex 在授权范围内采集的 1688 商品清单和素材。
2. 创建不可变采集快照并拆分 SKU。
3. 由用户逐 SKU 选择是否制作，并配置图片类型与数量。
4. 提取可追溯事实，生成俄语文本。
5. 使用 `gpt-image-2` 生成或编辑图片，程序叠加准确俄语文字、尺寸和数量。
6. 自动质检、人工确认、版本冻结并导出 Ozon 图片包和导入表。
7. 第一阶段通过真实 Ozon 导入验证后，再单独批准 Seller API 发布阶段。

## 文档入口

- 项目规则：[`AGENTS.md`](AGENTS.md)
- Codex 导航：[`Codex必读/00-项目导航.md`](Codex必读/00-项目导航.md)
- 总体设计：[`docs/superpowers/specs/2026-07-18-俄罗斯Ozon商品内容工厂-design.md`](docs/superpowers/specs/2026-07-18-俄罗斯Ozon商品内容工厂-design.md)
- 当前实施计划：[`docs/superpowers/plans/2026-07-18-第一阶段子阶段01-资料接收入库与SKU选择.md`](docs/superpowers/plans/2026-07-18-第一阶段子阶段01-资料接收入库与SKU选择.md)
- 技术选型决策：[`docs/decisions/ADR-0001-首版技术栈与部署边界.md`](docs/decisions/ADR-0001-首版技术栈与部署边界.md)
- 导入清单契约：[`docs/contracts/import-manifest.schema.json`](docs/contracts/import-manifest.schema.json)
- T06 实施计划：[`docs/superpowers/plans/2026-07-25-P0-S01-T06-幂等导入与异步SKU拆分实施计划.md`](docs/superpowers/plans/2026-07-25-P0-S01-T06-幂等导入与异步SKU拆分实施计划.md)
- T06 验证记录：[`docs/acceptance/P0-S01-T06-幂等导入与异步SKU拆分验证记录.md`](docs/acceptance/P0-S01-T06-幂等导入与异步SKU拆分验证记录.md)
- T07 设计：[`docs/superpowers/specs/2026-07-26-P0-S01-T07-SKU制作选择与图片配置领域规则设计.md`](docs/superpowers/specs/2026-07-26-P0-S01-T07-SKU制作选择与图片配置领域规则设计.md)
- T07 实施计划：[`docs/superpowers/plans/2026-07-26-P0-S01-T07-SKU制作选择与图片配置领域规则实施计划.md`](docs/superpowers/plans/2026-07-26-P0-S01-T07-SKU制作选择与图片配置领域规则实施计划.md)
- T07 验证记录：[`docs/acceptance/P0-S01-T07-SKU制作选择与图片配置验证记录.md`](docs/acceptance/P0-S01-T07-SKU制作选择与图片配置验证记录.md)
- T08 书面规格：[`docs/superpowers/specs/2026-07-27-P0-S01-T08-光序ERP中文管理端设计.md`](docs/superpowers/specs/2026-07-27-P0-S01-T08-光序ERP中文管理端设计.md)
- T08 架构决策：[`docs/decisions/ADR-0004-光序ERP管理端与浏览器上传边界.md`](docs/decisions/ADR-0004-光序ERP管理端与浏览器上传边界.md)
- T08 实施计划：[`docs/superpowers/plans/2026-07-27-P0-S01-T08-光序ERP中文管理端实施计划.md`](docs/superpowers/plans/2026-07-27-P0-S01-T08-光序ERP中文管理端实施计划.md)
- T08 验证记录：[`docs/acceptance/P0-S01-T08-光序ERP中文管理端验证记录.md`](docs/acceptance/P0-S01-T08-光序ERP中文管理端验证记录.md)
- P0-S02 正式规格：[`docs/superpowers/specs/2026-07-28-P0-S02-商业化SaaS与公网优先协作设计.md`](docs/superpowers/specs/2026-07-28-P0-S02-商业化SaaS与公网优先协作设计.md)
- P0-S02 实施计划：[`docs/superpowers/plans/2026-07-28-P0-S02-T01-商业化SaaS与公网优先实施计划.md`](docs/superpowers/plans/2026-07-28-P0-S02-T01-商业化SaaS与公网优先实施计划.md)
- 公网运行手册：[`docs/runbooks/Hostinger公网预览与域名切换.md`](docs/runbooks/Hostinger公网预览与域名切换.md)

## 安全红线

- 不绕过 1688 验证码、登录限制或访问控制。
- 1688 Cookie 和浏览器会话只保留在用户本地授权环境。
- `.env`、Token、Cookie、私钥、客户数据、数据库备份和未脱敏日志禁止进入 Git。
- 未选择的 SKU 不进入模型任务，不产生模型调用费用。
- 第一阶段不向 Ozon 生产账号写入任何数据。

## 当前验收与停止边界

1. [x] `P0-S01-T07` final fix round 2 已补齐严格整数输入、完整资料不足原因响应和 batch item status；后端全量 `750 passed, 90 skipped`。
2. [x] 修复后的整分支最终复审为规格符合性 PASS、代码质量 PASS，阻塞项和非阻塞项均为零。
3. [x] 用户已于 2026-07-27 书面验收 T07，并批准 T08 书面规格与 ADR-0004。
4. [x] T08 十六个工作包已完成；后端 `808 passed, 93 skipped`，前端 `194 passed`，受控 Chromium 3 项与真实存储 Chromium 5 项通过。
5. [x] 本机 `http://127.0.0.1:8080` 提供仅回环地址、合成测试数据的可操作同源预览。

`P0-S01-T01` 至 `P0-S01-T09` 已全部验收，并以标签 `P0-S01` 冻结。`P0-S02-T01` 已在分支 `codex/p0-s02` 正式登记为“草拟中”，当前设计范围为事实证据化与俄语商品文本；图片生成、公网生产部署和 Ozon 写入仍未开始。
