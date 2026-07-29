---
type: acceptance-record
stage_id: P0-S02
main_task_id: P0-S02-T01
status: 已验收
status_updated_at: 2026-07-29T12:50:45Z
accepted_at: 2026-07-29T12:50:45Z
verified_at: 2026-07-28T19:21:00Z
candidate_git_sha: 19bc7ce1866218766b54823df9137567e22ff599
evidence_git_sha: b8ab0f97ad5ee9bb7e46870b615d0053c2793ec9
pull_request: https://github.com/EasonLiu7/russia-ozon-content-factory/pull/3
---

# P0-S02-T01 商业化 SaaS 与公网优先验证记录

## 1. 结论

P0-S02-T01 的 WP01–WP05 已完成实施和技术验证。其业务 UI 纠偏任务
`P0-S02-T02` 和账户、组织与订阅入口分层任务 `P0-S02-T03` 均已于 2026-07-29
获用户验收，T01 已按阻塞前状态恢复为“已验证待验收”。
用户随后明确确认 T01 及 P0-S02 当前整体成果验收通过，T01 现为“已验收”。
本记录不代表已开放收费、自由注册、AI 生产调用、
Ozon 写入或多店铺运营。

## 2. 公网入口

| 通道 | 地址 | 验证结果 |
|---|---|---|
| Beta 官网 | `https://beta.yesri.fun` | HTTPS 200；客户 API 返回 404 |
| 协作预览 | `https://preview.yesri.fun` | 未认证 401；站点级认证有效 |
| 客户应用 | `https://app.yesri.fun` | 邀请账号登录、组织路由、刷新保持和退出通过 |
| 内部运营 | `https://ops.yesri.fun` | 未认证 401；站点级认证有效 |

四个通道均返回 HSTS、安全响应头和固定构建身份。部署应用镜像固定为
`19bc7ce1866218766b54823df9137567e22ff599`；后续仅修改 E2E 交互步骤的证据提交为
`b8ab0f97ad5ee9bb7e46870b615d0053c2793ec9`，没有改变运行产物。

## 3. 数据迁移与租户隔离

- P0-S01 PostgreSQL 和 MinIO 恢复点：
  `t09-backup-20260728T182248Z-7f96af96`。
- 该恢复点已在独立恢复项目完成摘要、迁移、登录、导入读取和清理验证。
- 公网数据库从恢复点迁移到 Alembic `0010_billing_resource_contracts`。
- 历史业务数据归入“光序内部组织”和“俄罗斯 / Ozon”业务空间。
- 在真实 PostgreSQL 上用事务回滚型双组织合成数据验证：
  `POSTGRES_TENANT_NEGATIVE_PASS read_hidden=1 write_rejected=1 rollback_only=1`。
- 对象键、异步任务、缓存键、幂等键和三账本查询均通过组织命名空间与自动化负向测试约束。

## 4. DNS、网络与运维

- Hostinger DNS 写入前使用验证接口；只新增 `beta`、`preview`、`app`、`ops` 四条 A 记录。
- 写入后复核根域、`www`、`admin`、MX 和 TXT 均未改变。
- Hostinger Docker 管理器已识别 `guangxu-erp-p0-s02`，运行服务 13 个，初始化任务 4 个正常退出。
- Hostinger 防火墙 `319536` 已同步，只允许入站 22、80、443；主机 UFW 规则一致。
- VPS 保留 2 GiB Swap；验证时根分区使用率 27%。
- 镜像回滚到上一固定 SHA 后再前滚到候选 SHA 均通过：
  `PUBLIC_IMAGE_ROLLBACK_PASS`、`PUBLIC_IMAGE_FORWARD_PASS`。

## 5. 自动化验证

| 门禁 | 结果 |
|---|---|
| 后端锁文件、Ruff、mypy | 通过 |
| 后端 pytest | `880 passed, 93 skipped` |
| 前端 Vitest | `220 passed` |
| 前端 TypeScript lint、生产构建 | 通过 |
| 公网 Shell 验收 | `PUBLIC_ACCEPTANCE_PASS` |
| 公网 Chromium E2E | `2 passed` |
| 真实 PostgreSQL 双组织负向验证 | 通过 |
| Compose/Caddy、DNS、HTTPS、HSTS | 通过 |
| 恢复点、独立恢复、镜像回滚与前滚 | 通过 |

93 个后端 skip 均为需要显式隔离 PostgreSQL、MinIO 或 Linux 环境的条件项；本次另有
真实 PostgreSQL 迁移、双组织负向验证、MinIO 恢复和 Hostinger Linux 公网验收，不把
skip 计作 pass。

## 6. 已知依赖例外

`npm audit --audit-level=high` 报告 React Router
`GHSA-qwww-vcr4-c8h2` 两项 high。当前稳定版仍受影响；强制降级到 7.11.0 会重新引入多项
已修复的 XSS、开放重定向和 DoS 问题。本项目是 Vite 静态 SPA，不启用 React Server
Components、Server Actions 或 Route Actions，FastAPI 写请求另有精确 Origin 门禁，因此
记录为不可达路径的限时例外，而不是把失败审计伪报为通过。升级版本可用后必须移除例外。

## 7. 相对批准计划的实际变更

1. PostgreSQL 恢复暴露 `0009`、`0010` UUID bind 类型不明确，迁移改用显式 UUID 类型绑定。
2. 公网 Compose 的 Caddy 固定 IP 与 Docker 动态地址池碰撞，新增独立动态 `ip_range`。
3. 公网账本验收补齐业务空间请求头，以符合 WP03 的双层租户上下文硬门禁。
4. 真实浏览器验收发现账号区没有退出入口，补充账号菜单、退出动作和缓存清理闭环。
5. VPS 本地递归 DNS 短暂缓存旧 NXDOMAIN；公网权威解析和证书正常，验收使用一次性
   `curl --resolve` 覆盖，没有修改系统 DNS。

以上变更均未扩大支付、AI 扣费、Ozon 写入、持久卷删除或既有 DNS 覆盖权限。

## 8. 用户最终验收范围

用户已从四个公网地址和本地预览检查官网内容、视觉层级、顶部与侧栏联动、组织上下文、
账本只读页面、邀请制登录和退出，并于 2026-07-29 明确确认 T01 及 P0-S02 当前整体成果
验收通过。最终分支合并与阶段冻结仍是后续独立集成动作，不在本次验收中自动执行。

客户应用验收账号为 `staging-owner@example.invalid`。密码不写入仓库或聊天记录；用户在
Hostinger 网页终端执行以下命令后，仅在自己的终端读取：

```bash
cd /opt/guangxu-erp/public
docker compose --env-file /etc/guangxu-erp/public.env \
  -f compose.public.yaml exec -T backend-app \
  cat /run/runtime/owner_password
```

`preview` 与 `ops` 的站点级账号同样只保存在 VPS 的 `/etc/guangxu-erp/public.env`，不在
GitHub 或验收记录中复制。验收密码已与公网运行时密钥同步，旧会话已主动失效；同步后重新
执行完整公网验收仍返回 `PUBLIC_ACCEPTANCE_PASS`。
