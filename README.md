# 俄罗斯 Ozon 商品内容工厂

本项目把用户有权使用的 1688 中文商品资料，转换为可审核、可追溯、可批量交付的俄罗斯 Ozon 商品内容。系统只服务俄罗斯市场和 Ozon 平台，不提供国家或平台切换。

## 当前状态

- 风险等级：L3
- 总体设计：已批准
- 当前阶段：`P0-S01 资料接收入库与 SKU 选择`
- 当前门禁：`P0-S01-T01` 至 `P0-S01-T05` 均已验收；`P0-S01-T06` 已完成实现、真实隔离集成验证和独立复审，当前为“已验证待验收”
- 当前分支：`codex/p0-s01-t06`
- GitHub Private 仓库：[`EasonLiu7/russia-ozon-content-factory`](https://github.com/EasonLiu7/russia-ozon-content-factory)，已核验为 `PRIVATE`

当前仓库已经具备 FastAPI 健康与认证接口、单账号权限和不可变审计、不可变对象存储、商品快照与 SKU 数据模型、幂等导入 API、PostgreSQL 事务发件箱、Celery Worker/Beat 有限重试与崩溃恢复、React 管理端壳、锁定依赖、八服务 Docker Compose 拓扑和 Caddy 同源入口。逐 SKU 制作配置和完整业务页面属于后续任务；当前不会调用 OpenAI 或写入 Ozon。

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

## 安全红线

- 不绕过 1688 验证码、登录限制或访问控制。
- 1688 Cookie 和浏览器会话只保留在用户本地授权环境。
- `.env`、Token、Cookie、私钥、客户数据、数据库备份和未脱敏日志禁止进入 Git。
- 未选择的 SKU 不进入模型任务，不产生模型调用费用。
- 第一阶段不向 Ozon 生产账号写入任何数据。

## 当前验收与停止边界

1. [x] `P0-S01-T06` 实现与第五次 Hostinger 隔离门禁完成。
2. [x] 本地全量门禁和独立复审完成，无未解决 Critical/Important。

`P0-S01-T01` 至 `P0-S01-T05` 已全部验收。`P0-S01-T06` 已验证待验收；用户验收前停止，不进入 `P0-S01-T07`，不部署 VPS，也不向 Ozon 写入数据。
