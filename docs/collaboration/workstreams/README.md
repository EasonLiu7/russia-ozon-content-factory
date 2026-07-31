# 全栈协作者入口 PRD 索引

本目录是 `chenjianx` 可领取的 13 个低业务耦合入口任务。开始前必须先读：

1. [全栈协作者开发总任务书](../05-全栈协作者开发总任务书.md)
2. [协作者 PRD 公共实现规范](../06-协作者PRD公共实现规范.md)
3. [协作进度与验收规则](../07-协作进度与验收规则.md)
4. [协作者文件边界与停止条件](../03-协作者文件边界与停止条件.md)

## 第一批：低风险优先入口

| 顺序 | 入口 ID | PRD | 交付重点 |
| --- | --- | --- | --- |
| 1 | `system-ecosystem-162` | [基础设置与字典](system-ecosystem-162-基础设置与字典.md) | 版本化公共配置、差异、生效与回滚 |
| 2 | `system-ecosystem-163` | [帮助与新手引导](system-ecosystem-163-帮助与新手引导.md) | 上下文帮助、角色化引导与完成记录 |
| 3 | `content-ai-047` | [模板中心](content-ai-047-模板中心.md) | 模板版本、变量校验、预览与发布 |
| 4 | `content-ai-045` | [图片处理](content-ai-045-图片处理.md) | 非生成式图片任务、派生关系与批处理恢复 |
| 5 | `workbench-009` | [运营计划与日历](workbench-009-运营计划与日历.md) | 计划、事件、负责人、提醒与冲突处理 |
| 6 | `workbench-010` | [公告与平台变更](workbench-010-公告与平台变更.md) | 公告发布、受众范围、阅读确认与版本历史 |

## 第二批：共享服务入口

| 顺序 | 入口 ID | PRD | 交付重点 |
| --- | --- | --- | --- |
| 7 | `system-ecosystem-164` | [支持工单与系统状态](system-ecosystem-164-支持工单与系统状态.md) | 工单生命周期、SLA、状态事件与用户沟通 |
| 8 | `system-ecosystem-159` | [通知规则](system-ecosystem-159-通知规则.md) | 事件订阅、渠道、静默期、去重与发送记录 |
| 9 | `data-bi-136` | [指标字典](data-bi-136-指标字典.md) | 指标口径、维度、版本、影响与血缘展示 |

## 第三批：L3 安全复核入口

| 顺序 | 入口 ID | PRD | 交付重点 |
| --- | --- | --- | --- |
| 10 | `system-ecosystem-155` | [开发者中心](system-ecosystem-155-开发者中心.md) | 应用、API 凭证、权限范围与使用记录 |
| 11 | `system-ecosystem-156` | [Webhook](system-ecosystem-156-Webhook.md) | 订阅、签名、投递、重试与重放防护 |
| 12 | `system-ecosystem-154` | [执行终端](system-ecosystem-154-执行终端.md) | 受控执行会话、审批、命令边界与审计 |
| 13 | `system-ecosystem-153` | [插件中心](system-ecosystem-153-插件中心.md) | 插件版本、权限声明、安装、停用与回滚 |

## 状态说明

当前 13 个入口的产品实施状态均为 `NOT_IMPLEMENTED`，现有官网只展示能力说明页。PRD 中的 `current_route` 是当前说明页，`target_route` 是实现后正式入口；不得把目标路由或静态界面误报为已上线能力。

机器可读交付状态见 [collaboration-workstreams.json](../collaboration-workstreams.json)。开发者可以领取任务、创建分支和提交 PR，但 CI、技术验收、产品验收、合并和部署必须由相应责任方或自动化证据确认。
