---
entry_id: system-ecosystem-156
title: Webhook
batch: 3
risk_level: L3
owner: chenjianx
status: NOT_STARTED
current_route: /workspace/capabilities/system-ecosystem-156
target_route: /o/:organizationSlug/w/:workspaceSlug/system/webhooks
---

# Webhook PRD

## 1. 产品问题与目标

客户系统需要接收ERP事件，但同步请求不能被客户端故障拖死，也不能泄露其他组织数据。本入口管理端点、事件订阅、签名、投递、重试、停用和重放。

最终结果：管理员可创建HTTPS端点、选择事件、完成验证、接收签名事件、查看逐次投递结果并安全重放；失败端点按规则退避和自动暂停。

## 2. 用户与权限

`webhooks:manage` 可创建、轮换签名密钥、暂停和重放；`webhooks:read` 只读。事件选择还受对应业务数据权限约束。OPS默认只看运行健康，不读取客户payload。

## 3. 页面结构

主表格展示端点名称、URL主机、事件数、状态、成功率、最近投递和连续失败。详情含事件订阅、签名版本、投递日志、响应摘要和重放。创建向导包含URL、安全校验、事件、过滤器和验证请求。

## 4. 核心对象与字段

- `WebhookEndpoint`：名称、HTTPS URL、状态、签名密钥版本、订阅、过滤、超时、创建人。
- `WebhookEvent`：稳定事件ID、组织、类型、发生时间、对象引用、Schema版本、payload。
- `WebhookDelivery`：事件、端点、尝试、状态、HTTP码、耗时、下次重试、响应摘要。

## 5. 状态与规则

端点 `PENDING_VERIFICATION → ACTIVE → PAUSED/DISABLED`。事件ID全局稳定；同一事件和端点最多一个逻辑投递，多次尝试共享ID。签名覆盖时间戳和原始body，接收端可防重放。只允许HTTPS，阻断localhost、内网、云元数据地址和DNS重绑定风险。

## 6. 投递策略

异步投递，短超时，指数退避加抖动，达到上限进入失败并告警；连续失败可自动暂停。2xx视为成功，3xx不自动跨域跟随，4xx按策略不重试或有限重试，5xx和网络错误重试。人工重放创建新尝试但保留原事件ID和审计。

## 7. API

实现端点CRUD/验证/暂停/恢复/密钥轮换、事件类型目录、投递列表/详情/重放。响应正文只保存限制长度、脱敏后的诊断；签名密钥明文只显示一次。

## 8. 异常与恢复

覆盖SSRF、证书错误、DNS变化、超时、429、5xx、过大响应、签名轮换和队列重复消费。投递系统故障不能阻塞原业务事务，事件通过outbox或等价机制可靠产生。

## 9. 明确不做

不允许任意自定义请求头携带长期密钥、不允许HTTP和内网URL、不把Webhook当作自动化写入引擎、不允许跨组织事件订阅。

## 10. 验收场景

1. 创建测试HTTPS端点，通过验证后变为ACTIVE。
2. 同一事件即使队列重复消费也只有一个逻辑投递。
3. 验证签名、时间戳和Schema版本正确。
4. 接收端返回500时按退避重试，成功后停止。
5. 内网和云元数据URL被拒绝；重定向不绕过限制。
6. 组织A端点不收到组织B事件，日志不泄露完整payload。

## 11. 测试、审查与交付

必须包含SSRF、签名、防重放、outbox幂等、退避、自动暂停、密钥轮换和隔离测试；使用本地受控接收器，不调用未知公网地址。安全审查通过后才能合并。
