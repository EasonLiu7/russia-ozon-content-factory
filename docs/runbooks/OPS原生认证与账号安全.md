# OPS 原生认证与账号安全

## 入口和身份边界

- 地址：`https://ops.yesri.fun`
- 登录账号通过 `OPS_ACCOUNT_EMAIL` 配置，默认 `ops@yesri.fun`。
- 只有具备 `ops:access` 的独立 OPS 管理账号可以登录。
- 普通 ERP 账号即使密码正确，也会收到明确的权限拒绝。
- `preview.yesri.fun` 的 Basic Auth 保持不变。

## 首次部署

在 VPS 创建独立密码文件，文件内容不写入 Git 或 `public.env`：

```bash
install -d -m 700 /etc/guangxu-erp
install -m 600 /dev/null /etc/guangxu-erp/ops-account-password
```

将初始密码写入该文件后，在 `/etc/guangxu-erp/public.env` 配置：

```dotenv
OPS_ACCOUNT_EMAIL=ops@yesri.fun
```

部署流程会执行 `create-ops-admin`。账号已存在时只核对 OPS 权限，不会重置密码。

## 后台修改密码

登录后进入 `/ops/account/security`：

1. 输入当前密码；
2. 输入并确认 12 至 128 位新密码；
3. 提交成功后，当前账号的全部旧会话立即失效；
4. 使用新密码重新登录。

密码不会进入页面缓存、应用日志或审计内容。审计只记录账号、请求标识、动作和时间。

## 上线前安全加固

- 轮换内测临时密码；
- 引入 MFA 或 WebAuthn；
- 增加 OPS 管理员邀请、禁用和应急恢复流程；
- 对敏感操作增加二次确认、限流、审批和细粒度审计；
- 继续禁止向客户账号授予 `ops:access`。
