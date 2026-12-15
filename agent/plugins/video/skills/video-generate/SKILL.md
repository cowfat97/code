---
name: video-generate
description: Use when submitting, polling, cancelling or recovering H3 Ref2VA shot generation through configured ComfyUI tools in Codex.
---

# 逐镜生成与恢复

先读 [README](../../README.md) 的任务与回执格式以及 [2D 规范](../../references/production-2d.md)。Python 是台账，不是生成器；只有真实工具执行并取得真实产物才算生成。

## 恢复优先

先运行 `status`。任何 `submitting` 或 `running` 任务先恢复，禁止新提交。重复 `reserve` 返回 `recover_only` 时仅恢复，不能再调用 enqueue。

- 有 prompt_id：对任务保存的服务目标调用 `queue(action="status", prompt_id=...)`，按需 `get_history(action="list", prompt_id=...)`；登记明确对应的 `observe` 回执。
- 没有 prompt_id：查看原提交工具响应、指定服务的队列和历史，用运行副本及输入参数核对，不凭“最新一条”猜测。找到任务后执行 `submitted` 补回准确 ID。
- 仍无法确定是否提交：保持 submitting，向用户报告待核对。`not_found`、网络错误、重启后历史丢失都不能证明未提交。只有人工核对并明确确认未提交时，才可通过 `reconcile` 回执解除；不是用布尔字段自行猜测。
- failed/cancelled 后重试：新 attempt，加 `--retry-of` 指定最后一次失败/取消的任务。不得自动增加收费尝试。

## 首次提交

1. 检查当前输入全部批准且 `needs_review=false`。先运行 sample_shot；样片获用户观看批准后，再生成其他镜头。
2. 读取明确配置的 ComfyUI 工具。没有工具或目标不可达时报告 `service_unavailable`；不安装替代平台、下载模型或伪造成功。确认工具的实际目标和 config.target 一致。
3. 以用户提供/从可用实例导出的真实 API 工作流创建独立运行副本。检查模式、模型文件、全部节点、素材端口、提示词、种子、步数、尺寸、帧数、fps、保存节点和输出名。仅将逐项审计过的节点类写入 allowed_nodes。未知节点或收费性质不明时不能通过检查。
4. 需要上传私人素材时先取得相应授权；本地路径并不证明远端 ComfyUI 已有输入。核验 `service_input` 确实对应批准的参考文件。无权限或素材不可用则停止提交。
5. 对指定服务执行只读 health/模型/节点/工作流检查，按当前工具 schema 验证运行副本。逐项核对图内提示词和输入版本，填写 README 的 preflight JSON；这些布尔值记录本次真实检查，不是默认填 true。文件保存后计算 SHA-256。
6. 在授权范围内执行 `reserve`。**只有返回 ok:true 且 action=submit_once 的这一次调用，才允许提交一次。**将同一 SHA-256 的图原样交给 `enqueue_workflow(action="enqueue", workflow=...)`；若在预留之后修改图，禁止提交。保持 seed，不用 rerun/run_template 自动改参数。
7. 立即用工具返回的 prompt_id 执行 `submitted`。工具超时、连接断开或本地写入冲突后走恢复；不重发。持续查询同一任务，completed 只进入 pending_review。
8. 获取具体 history 输出，下载/保留到配置输出目录的新文件名。下载新生成媒体与上传私人输入是不同动作。执行 attach 后交给 [video-review](../video-review/SKILL.md)。

Python 不会联网验证 preflight/receipt 的真伪；调用方必须来自上述真实工具响应。禁止用模拟回执替代正式运行。

## 取消

`cancel` 只保存取消意图。先查看同一目标队列，待排队任务使用带 prompt_id 的 `cancel_queued`。运行任务的 `cancel` 工具可能升级为释放全局显存；本插件不授权这种升级，除非有明确单任务安全方式和授权，否则报告无法安全取消并继续查询。不得 clear/free/restart 或影响别人的任务。

核验实际停止后才登记 cancelled；完成赢得竞态时登记 completed 并等待验收，不伪造取消成功。没有 prompt_id 的未知提交按恢复流程处理。
