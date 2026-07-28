# Hostinger 公网预览与域名切换

## 目标与固定边界

P0-S02 使用 Hostinger VPS `1790103` 和 `yesri.fun` 的四个独立入口：

| 入口 | 用途 | 访问边界 |
|---|---|---|
| `beta.yesri.fun` | 公开官网和功能说明 | 不代理 API、登录、工作区或对象存储 |
| `preview.yesri.fun` | 受控设计与业务预览 | Caddy Basic Auth + 邀请制应用账号 |
| `app.yesri.fun` | 用户最终验收入口 | 仅邀请制账号，没有自由注册或真实收费 |
| `ops.yesri.fun` | 内部运维入口 | 独立 Basic Auth；不得向客户发放凭据 |

四个入口必须使用同一个 40 位 Git SHA，禁止 `latest`。根域、`www`、`admin`、
MX 和 TXT 不属于本阶段变更范围。真实支付、退款、发票、AI 扣费和 Ozon 生产写入
仍然关闭。

## 发布前门禁

1. GitHub 仓库必须为 Private，当前分支通过全量验证。
2. `compose.public.yaml` 必须在 Linux Docker Compose 中通过 `config -q`。
3. `infra/caddy/Caddyfile.public` 必须通过 Caddy 2.10.0 验证。
4. 现有 P0-S01 数据先运行 `staging-ops.sh backup`、`restore-verify` 和
   `cleanup-verify`，只使用 `status=complete` 且摘要匹配的恢复点。
5. Hostinger DNS 变更前后分别读取完整区域，确认只增加四条 A 记录。

## 运行时秘密

`/etc/guangxu-erp/public.env` 权限固定为 `0600`，不得进入 Git。至少包含：

- `GIT_SHA`、`APP_VERSION`
- 四个域名和 ACME 邮箱
- preview 与 ops 的用户名、明文密码和 Caddy 密码哈希

PostgreSQL、MinIO 和初始 owner 密码由只读运行时卷生成。命令输出、验收文档和
Git 历史不得记录任何明文密码、会话 Cookie、对象 key 或连接串。

## 首次数据迁移

首次部署先构建固定 SHA 镜像，再执行：

```bash
bash scripts/public-data-migrate.sh \
  --source-backup /var/backups/guangxu-erp/p0-s01-staging/t09-backup-<id> \
  --confirm-empty-target
```

脚本只允许从批准的备份根读取、校验 PostgreSQL 与 MinIO 摘要、确认目标数据库
为空、恢复到独立卷、把旧桶对象镜像到新桶，并前向迁移至
`0010_billing_resource_contracts`。脚本不执行 Alembic downgrade，不覆盖非空
数据库。

## 发布、验收与回滚

```bash
GIT_SHA=<40位候选提交> bash scripts/public-deploy.sh deploy

bash scripts/run-p0-s02-public-acceptance.sh \
  --project guangxu-erp-p0-s02 \
  --git-sha <40位候选提交> \
  --beta-url https://beta.yesri.fun \
  --preview-url https://preview.yesri.fun \
  --app-url https://app.yesri.fun \
  --ops-url https://ops.yesri.fun
```

应用镜像回滚只切回已验证的上一固定 SHA，不执行数据库降级。若迁移不兼容，
停止写入并从已通过独立恢复验证的恢复点重建。DNS 回滚只删除本次新增的四条
A 记录；若需要触碰任何既有记录，必须停止并重新批准。

Hostinger 每日 VPS 备份继续作为主机级恢复层；应用级 PostgreSQL/MinIO 恢复点
继续保留最近三个完整副本。发布后必须再次执行独立恢复验证和残留检查。
