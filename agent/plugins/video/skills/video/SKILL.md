---
name: video
description: Use when the user starts or resumes a 2D H3 Ref2VA video project in Codex, or asks which production stage is ready.
---

# Video 项目入口

本插件的终点是**逐镜片段包**，不是完整剪辑成片。只支持图像/参考资产驱动的 2D H3 Ref2VA 路线；3D 视觉风格不代表网格、骨骼或 Blender 生产。其他路线先说明当前范围，不套用本路线。

先读插件根目录 [README](../../README.md)。本技能位于 `skills/video/`，插件根在 `../..`。运行前确认用户指定的项目根、输出目录、Python 3.11 解释器和已安装的 `plugin_base` API 1，使用解释器的绝对路径；依赖初始化见 README。不要自动写私人 Vault、安装模型、增加平台或扩展权限。

已有项目先执行：

```sh
"$VIDEO_PYTHON" "$VIDEO_PLUGIN_ROOT/scripts/video.py" --root "$VIDEO_PROJECT_ROOT" status
```

三个变量均由本次上下文显式确定，不把示例变量当作已配置环境。读取现有简报、当前版本及任务状态，按需进入：

- 简报、剧本、资产登记、分镜、提示词：[video-plan](../video-plan/SKILL.md)。
- 服务检查、首次提交、失败或中断恢复：[video-generate](../video-generate/SKILL.md)。
- 已有片段检查、人工验收及索引：[video-review](../video-review/SKILL.md)。

新项目读取 [2D 规范](../../references/production-2d.md)，仅创建当前阶段需要的文件。缺少媒体可以写草案并列明缺口；提示词、参考描述、测试替身都不能登记成正式媒体完成。

每次回复说明：当前阶段、真实产物及版本、技术验证、仍待用户观看/决定的内容。用户明确的阶段确认可复用，不反复请求；收费生成、上传私人素材和发布必须有对应明确授权。创作批准不自动授权这些外部动作。
