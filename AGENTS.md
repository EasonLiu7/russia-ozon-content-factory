# 本项目 Codex 工作规则

Codex 每次开工前必须按顺序阅读：

1. `Codex必读/00-项目导航.md`
2. `Codex必读/01-项目目标与非目标.md`
3. `Codex必读/02-业务术语与核心规则.md`
4. `Codex必读/03-技术架构与目录说明.md`
5. `Codex必读/04-数据权限与安全红线.md`
6. `Codex必读/05-运行测试与验收命令.md`
7. `Codex必读/task-registry.yaml`
8. `Codex必读/06-当前阶段实施真源.md`
9. `Codex必读/07-变更决策与已知风险.md`
10. `Codex必读/08-用户技术偏好适配.md`

强制约束：

- 一次只实施当前真源指定的一个子阶段。
- 不得修改范围外代码，不得自动进入下一阶段。
- 架构、依赖、数据库、权限、财务和历史数据变更必须先报告影响并获得批准。
- 完成后运行真实测试并提供结果；没有证据不得声称完成。
- 前端必须启动本地预览服务并给出可访问 URL，不强制截图。
- 推送前核对 Git 根、`origin`、Private 可见性和敏感文件。
- 发现真源冲突、未提交改动冲突或安全风险时停止并报告。
- 当前明确需求优先于历史偏好；观察偏好未经确认不得作为强制决策。

任务编号与状态治理：

- 阶段、主任务、工作包、步骤分别使用 `P<阶段>-S<两位>`、`<stage_id>-T<两位>`、`<main_task_id>-WP<两位>`、`<work_package_id>-ST<两位>`。
- `Task/Txx` 只表示主任务；独立实施计划的内部执行单元必须使用完整工作包 ID，不得复用 `Task N`。
- `Codex必读/task-registry.yaml` 是结构化状态真源；`06-当前阶段实施真源.md` 与独立计划 frontmatter 是同步投影，`08-用户技术偏好适配.md` 不保存动态任务进度。
- 开工、每次状态变化和收尾都必须运行：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/验证-任务编号与状态.ps1 -ProjectRoot .`。
- PowerShell 7 等价命令：`pwsh -NoProfile -File scripts/验证-任务编号与状态.ps1 -ProjectRoot .`。
