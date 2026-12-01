---
name: video-review
description: Use when inspecting generated shot clips, recording a user's review decision or producing the accepted shot-clip index.
---

# 片段验收与索引

先读 [README](../../README.md) 的 attach、accept、reject 和 index 约定。运行 status，检查任务来源、精确输入版本、simulated 和 needs_review。

1. 外部任务 completed 不等于已验收。取得该 prompt_id 对应的实际输出；保存新文件，保留其他 attempt 的历史文件。Python attach 对正式片段调用 ffprobe 检查尺寸、帧率、时长和按配置要求的音轨，并记录内容摘要。缺少 ffprobe 或检查失败必须明确报告，不改用模拟模式绕过。
2. 给用户展示本地产物的绝对路径预览或现有工具支持的媒体预览，说明镜号、任务、版本及技术检查结果。不要把不可访问的远端路径称为本地已保存。
3. 复核身份、服装、人物数量、站位、轴线、视线、持物、场景、光向、动作起止、对白和声音；动作自然度、节奏、情绪与审美须用户观看确认。技术通过不自动调用 accept。
4. 用户明确批准才执行 accept 并记录批准者/会话依据；用户拒绝时 reject，下一次通过新 attempt 重试。先前对剧本、提示词或样片的批准不代表批准本次输出。
5. 当前所有镜头均已验收且输入与文件摘要未变时，运行 index；它只输出逐镜片段包索引，包含实际生成与保留时长的区别，不会拼接、混音、发布或上传。

测试替身任务即使 accept，依然 simulated=true。`index --include-simulated` 只用于测试；输出必须称为“模拟片段包验证”，不能称正式媒体或成片。正式 index 默认排除模拟任务。

上游版本或任何已登记文件改变后，needs_review 阻止旧片段交付；保留旧验收历史，重建受影响输入和镜头版本，再生成/验收。不得修改 state 文件来清除标记。
