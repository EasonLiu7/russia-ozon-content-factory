# 本地与 Hostinger 隔离预发布

## 固定边界

- 日常控制面：Hostinger Docker 管理器/API。
- root SSH：只用于一次性宿主初始化和应急恢复，不作为日常部署入口。
- 项目：`guangxu-erp-p0-s01-staging`。
- 目录：`/opt/guangxu-erp/p0-s01-staging`。
- 应用：VPS `127.0.0.1:18080`。
- 上传代理：VPS `127.0.0.1:19000`。
- 备份：`/var/backups/guangxu-erp/p0-s01-staging`。
- 不配置域名、DNS、HTTPS 或公网业务端口。

运行 `.env`、Hostinger Token、SSH 私钥、数据库/MinIO 密码、主管理员初始化口令和备份内容不写入仓库，也不得复制到验收记录或命令输出。

## 预检

先在 Hostinger 控制台确认目标 VPS、实际 SSH 端口、当前活动会话和控制台恢复能力，再运行：

```bash
sudo bash scripts/staging-ops.sh preflight
```

出现以下任一情况立即停止：目录或端口被其他项目占用、`172.31.90.0/24` 路由冲突、磁盘达到 80%、Docker/Compose 不可用、目标 VPS 与登记不一致。

## 一次性宿主初始化

公钥文件由用户安全上传到 VPS 临时路径；脚本只读取公钥，不读取本机私钥。

```bash
sudo bash scripts/staging-ops.sh host-apply \
  --ssh-port <已核实端口> \
  --confirm-console-recovery \
  --authorized-key-file <临时公钥路径>
```

脚本先允许已核实的 SSH 端口，再启用 UFW 默认拒绝入站；创建无 sudo、无 docker 组的 `guangxu-tunnel` 账号，只允许转发 `127.0.0.1:18080` 和 `127.0.0.1:19000`。若宿主没有 Swap，创建本任务专用 2 GiB swapfile，并设置 `vm.swappiness=10`，不重启 VPS。

执行后必须保留当前会话，并从新终端验证独立 SSH 登录成功：

```bash
sudo bash scripts/staging-ops.sh host-verify --ssh-port <已核实端口>
```

失败时使用仍存活的会话或 Hostinger 控制台运行精确回滚；不得关闭或替换既有 root SSH 应急能力。

## 部署与凭据

Hostinger Docker 管理器/API 从私库候选提交创建或更新 Compose 项目。所有运行凭据在安全控制面生成和注入；镜像标签必须是至少 12 位 Git SHA，禁止 `latest`。部署顺序、健康检查和业务验收由 T09 脚本执行。

## 本机 SSH 隧道

```bash
ssh -N \
  -L 18080:127.0.0.1:18080 \
  -L 19000:127.0.0.1:19000 \
  guangxu-tunnel@<VPS主机>
```

建立后访问 `http://127.0.0.1:18080`。浏览器上传端点固定为 `http://127.0.0.1:19000`。禁止增加 `GatewayPorts`、任意 `PermitOpen` 或把隧道账号加入特权组。

## 回滚宿主初始化

只有确认 Hostinger 控制台恢复可用且实际 SSH 端口未变化时才能执行：

```bash
sudo bash scripts/staging-ops.sh host-rollback \
  --ssh-port <已核实端口> \
  --confirm-console-recovery
```

回滚只移除本任务标记的隧道账号配置、专用 swapfile/sysctl 片段和本任务 UFW 规则，不删除项目持久卷、备份或 root SSH 配置。

## 应用级备份与恢复

备份固定写入 `/var/backups/guangxu-erp/p0-s01-staging`，仅保留最近 3 个完整恢复点。每个恢复点只包含 PostgreSQL 自定义格式逻辑备份、MinIO 数据归档和不含秘密的 `manifest.json`；运行凭据、对象 key、连接串和预签名 URL 不进入清单。

```bash
bash scripts/staging-ops.sh backup \
  --project guangxu-erp-p0-s01-staging
bash scripts/staging-ops.sh restore-verify \
  --project guangxu-erp-p0-s01-staging
bash scripts/staging-ops.sh cleanup-verify \
  --project guangxu-erp-p0-s01-staging
```

`restore-verify` 只在带唯一运行 ID 的独立临时网络、容器和新卷中恢复，并验证迁移 head、核心表计数、关键约束、合成账号登录、导入读取、审计读取和对象摘要。无论成功或失败都只清理该次临时资源；持久预发布项目及其权威卷不属于清理范围。

## 不可变镜像回滚演练

先确认上一不可变镜像和当前候选镜像均已由精确 Git SHA 构建，再执行：

```bash
bash scripts/staging-ops.sh rollback \
  --project guangxu-erp-p0-s01-staging \
  --previous-sha <40位上一候选SHA> \
  --candidate-sha <40位当前候选SHA> \
  --verify
```

兼容迁移只切换应用镜像并保持持久卷；不执行 Alembic downgrade。若迁移不兼容，必须从已经通过 `restore-verify` 的恢复点重建，不能在持久数据库上盲目降级。
