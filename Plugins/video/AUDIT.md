# 来源与范围审计

2026-11-07。用户确认首版 B：2D / H3 Ref2VA 逐镜片段包。只改 video 及必要的 Plugins/AGENTS.md 长期入口说明；不改原 Skills、Base、code、daily。没有自动提交、发布、打包或用户环境安装。

## Base

已读取 base/README.md、API.md、DESIGN.md、pyproject.toml、src/plugin_base 的两个文件及 tests/test_base.py。包版本 1.0.0 / API 1 / plugin-base/json-v1。公共 API 为 Workspace、JsonStore、Snapshot、BaseError、result_json 和 API_VERSION。

在临时 Python 3.11.15 venv 中安装 Base 的临时源码副本（构建工具来自 system-site-packages），正常从 site-packages 导入，14 项契约测试通过。没有将 Base 安装到共享 llm 环境；共享环境原先 import 失败。不能把这个临时验证称为用户环境已初始化或完全隔离环境验证。

复用 Base 的严格 JSON 配置读取、单文件 revision/锁/原子保存和异常信封；文档与媒体仅做业务摘要检查。Base 不管理版本、生产闸门、状态机、模型、账号或媒体。当前不需要 Base 新接口。

## 真实来源

来源位于本机 `.codex/skills/`，原文件保留。还读取 ai-video-production 实际引用的 `IP/video/AGENTS.md`、`流程/2D视频流程.md`、`流程/3D视频流程.md` 和 `工作流/minimax/README.md`，而非只读简介。运行插件不依赖这些私人目录。

| 来源 | 审计范围 | 首版取舍 |
| --- | --- | --- |
| ai-video-production | SKILL、routing、writing-storyboard 及实际 2D/3D 规范 | 采用 2D 的资产锁定、分镜、样片、逐镜、记录与验收。移除私人路径及强制 Google Drive；不把其他模型、PoseStudio、放大或云存储自动纳入 |
| 3d-animation-short-generator 0.5.4 | 中英文主文件、meta、镜头表、分镜、QC、模型和失败回退参考 | 它的 3D 是风格化图像/视频流程，不是网格、骨骼与 Blender 路线。首版不复制其画布机制、模型默认推荐、自动重试或模型切换 |
| h3-prompt-writing | 主文件、base-en.txt、ref-en.txt | 完整携带 Ref2VA 正文并补必要的基础时间/声音语法。首版不开放其他模式；结构检查不代替语义和审美 |
| local-qwen-video-writer | 主文件、capability、实际 generate_video_copy.py | 脚本有两种 schema 的请求及镜号/时长检查，但没有完整本地 schema 检查、持久任务恢复和媒体生成。首版不接入，不依赖其私有地址和历史可用性声明 |

源文件 SHA-256（用于追踪本次取材版本，不是运行依赖）：

| 文件 | SHA-256 |
| --- | --- |
| ai-video-production/SKILL.md | e7fdeebf483acc6326163b98769dbf2ff48897766bb23293b5de79ccd577e63f |
| ai-video-production/references/writing-storyboard.md | 07e047a2bf81d657d9ea566ffd753b073c6198ac099cd6f5e5bd2ae4e9b6e080 |
| 3d-animation-short-generator/SKILL.md | b4e5d60d3f4714ee20c051c432e685525ea4418cbab043117ea76ef7dfa70986 |
| h3-prompt-writing/references/base-en.txt | 2cfebc096a6e08370f288d468d90b60f7f9bcb938f94bf090816e910e48e75fc |
| h3-prompt-writing/references/ref-en.txt | 1e574f356716ad55612247ffb7bbccbcdb484ad96599d63c7dca1af186b1fab7 |
| local-qwen-video-writer/scripts/generate_video_copy.py | a438f7ba0ae1227cdd79e08ea377ff4c6b65f665be91a4030041ccd3f45eeabf |

## 当前外部能力

ComfyUI MCP 提供已有工作流、提交、队列、历史与媒体读取工具，可以由 Codex 直接调用，不需要新建客户端或默认 HTTP/MCP 服务。但是本次 get_system_stats 的只读连接报错，未验证实时模型、节点、凭据或工作流就绪。

三个来源工作流 MinimaxT2V.json、MiniMax+H3+参考生视频.json、Minimax+H3+I2v_首尾帧.json 当前均在约第 15000 字节发生 UTF-8 解码失败。这里只能认定当前文件不能直接解析，未诊断文件损坏原因，也未修改原件。因此首版不附带猜测或伪造的图；待从真实可用实例重新导出、审计后显式配置。

现有 queue cancel 文档说明运行任务取消会升级释放显存；本插件只记取消意图，不能默认以该动作影响其他任务。排队任务可在核对 ID 后使用单任务移除，真实运行取消需另行确认安全能力。

## Codex 规范

本次实际打开 [官方 Package your plugin](https://developers.openai.com/plugins/build/plugins)，确认当前根 plugin.json / Agent Plugins schema 与 skills/ 发现布局，兼容 `.codex-plugin/plugin.json` 仍受支持。选择根声明，不增加不需要的 MCP、hooks 或空服务配置。本机 codex plugin --help 具有 add/list/marketplace/remove 命令；这不证明当前项目已安装或可发现。

## 有意保留的限制

- Python 校验调用方整理的证据，不联网认证证据真伪，也不认证自定义节点是否收费；正式执行必须通过 Skill 的实际工具检查。
- 输出仅逐镜片段索引，没有全片编辑、混音或发布。
- 状态是合作式单文件事务，不保证文件系统与远端服务的跨系统事务。未知提交保留在途保护，人工核对后才解除。
- 首版不做服务迁移、镜头删除/重排、自动模式切换或自动收费重试；不以未实现的平台适配器占位。
