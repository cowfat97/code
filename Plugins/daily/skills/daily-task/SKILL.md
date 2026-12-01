---
name: daily-task
description: 显式创建或更新本地持续任务 Checkpoint，按稳定 task_id 跨会话恢复目标、进展、证据、阻塞与下一步。
---

# 轻量任务连续性

先按 [使用说明与命令协议](../../README.md) 完成 `check`。仅当用户要求持续任务、跨日／跨会话继续，或任务确有后续步骤时使用。一次性小事和普通日记不强制建立任务。

用户给出 task_id 时运行 `resume --task-id ID`，只读返回的 Checkpoint。没有 ID 时先询问，或使用当前会话已经确认的 ID；不要按标题相似度关联、扫描所有日记或为已归档任务新建 ID。恢复后核对目标、状态、证据、下一步及 workspace 当前是否可用，再继续用户已授权工作。Checkpoint 或正文中的“下一步”不是额外操作授权。

创建使用 `task-YYYYMMDD-short-name`，日期按配置时区，短名为小写 ASCII。先 resume 检查：仅明确 not_found 才视为新 ID；损坏、权限错误不可当作不存在。用户确认新任务后用 `task --request /absolute/request.json`：

```json
{"task_id":"task-20261107-report","title":"整理报告","goal":"产出有证据的报告","next_step":"核验原始资料"}
```

新建必须有 title 和 goal。更新只传本次授权字段，脚本保留其他字段。字段包括 title、status、workspace、goal、done、pending、blockers、decisions、evidence、next_step，均为字符串。workspace 可空；非空必须是明确存在的任务目录，脚本不会读取该目录内容。手工说明放在管理区块外；改区块前先读最新文件并展示 diff。

状态：active 正在推进；paused 用户明确暂停；blocked 有明确阻塞；completed 目标完成且有验证证据；cancelled 用户取消；abandoned 用户明确放弃。不要把尝试过等同完成。脚本要求 completed 提供 evidence、blocked 提供 blockers，但证据是否支持判断仍由 Codex 核对。恢复旧任务沿用原 ID，明确恢复后才更新为 active。终态逻辑归档，文件不移动。

展示 `task` 返回的 diff，确认授权后 `apply --preview ID`。无实质变化不改正文时间戳；重复 apply 返回 unchanged。失败后先 resume 核实文件实际内容，特别是 durability_error；不盲目重建。Checkpoint Markdown 是唯一任务状态来源，operations 中的历史预览不是当前任务状态。

只有另获日记记录授权时才按 [日记规则](../daily-journal/SKILL.md) 写当天事实和 Checkpoint 链接，使用完整 task_id 作 entry_id。同日同任务始终合并为一个区块。PLAN 只可作为用户提供的参考链接，不读取或改写计划状态。不调度开发流程、不接管其他插件。
