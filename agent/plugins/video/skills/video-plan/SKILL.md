---
name: video-plan
description: Use when preparing or revising a video project's brief, script, asset cards, shot plan or H3 Ref2VA prompts before media generation.
---

# 生产准备

读取 [README](../../README.md) 的初始化、数据格式及命令；完整读取 [2D 规范](../../references/production-2d.md)，写正式 H3 提示词时读取 [Ref2VA 规范](../../references/h3-ref2va.md)。以当前用户批准的事实和现有文件为准。

1. 确认简报中的目标时长、画幅、声音、交付终点、资产和服务边界；使用 [简报模板](../../templates/brief.md)。
2. 按 [剧本模板](../../templates/script.md) 写可表演的动作、对白和结尾状态。让用户确认后登记/批准当前版本。无需另装旧 Skill 依赖或调用本地 Qwen。
3. 根据 [资产卡模板](../../templates/asset-card.md) 建立角色和场景卡，登记用户提供的真实参考文件、来源、用途和批准版本。角色卡是身份依据，场景卡是环境依据；静态图片不等于 3D 网格。
4. 按 [分镜模板](../../templates/storyboard.md) 拆分 SH01 等镜号。保留起点—主要动作—终点、轴线、视线、持物、光向与声音。目标保留时长之和等于项目时长；生成帧数/fps 决定有效生成时长，两者分别记录。
5. 只写 Ref2VA 正式提示词，用六个固定字段。给实际图片/视频/音频分配唯一引用标签，`service_input` 记录真实服务侧输入名；未上传素材先列为缺口，不编造路径。图像输入应按批准用途引用；不能因方便静默改成 T2VA、I2VA 或 FL2VA。
6. 为每镜登记精确 `id/version` 输入，运行 `shot` 结构检查。创作与连续性须人工复核；结构校验不自动批准镜头。批准后才调用 `approve-shot`。

登记顺序：brief → script → character/scene → reference/storyboard → prompt → shot。`depends_on` 必须覆盖实际依赖，镜头的 `inputs` 必须包含当前脚本、卡、分镜、提示词及参考媒体版本。引用格式与可运行命令见 README。

修改时写新的 `-v2` 文件，使用同一 ID 登记下一版本；保留旧文件。若 hero 更新，先查看 `status` 的下游 `needs_review`；重建依赖新 hero 的卡/分镜/提示词和镜头版本。旧 SH01 样片不再解锁 SH02，必须重新验收当前输入的代表性样片。不要通过重复 approve 旧引用或手改 JSON 消除失效。

缺资产、服务或模型时，完成能够检查的准备产物并列出缺口；不能宣称已完成媒体生成。
