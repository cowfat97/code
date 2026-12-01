# 审计与范围

本次开始时 Plugins/base 为空，code/video 只有占位文件，未发现任何 Base 约定文件。仓库及当前 Python 环境未发现 `plugin_base` 导入冲突；未声明已注册或占有 PyPI 名称。本次不发布 PyPI。

## 只读来源

- 根 AGENTS.md、Plugins/AGENTS.md：最少修改、显式配置、保护用户改动、真实入口验证。
- development-workflow/SKILL.md、references/development.md、scripts/dag.py（经 `.codex/skills` 链接定位 IP/gene）：严格 JSON、摘要、Checkpoint 局部写入、锁与原子替换；阶段门禁和调度属于 code。
- task-continuity/SKILL.md、references/task-start.md、checkpoint.md：任务身份、恢复、先读后改和状态所有权；分类、PLAN 与 Markdown 约定属于 daily/code 业务。
- daily-journal/SKILL.md、references/journal.md、paths-and-ids.md：显式根路径、保留手工编辑、路径集中管理；主体是 Markdown，不强制改用 JSON 状态库。
- ai-video-production/SKILL.md（链接实际定位 IP/gene）、IP/video/AGENTS.md，以及 2D/3D 流程中路径、运行记录、版本和配置规则：工作流配置读取、运行引用保存有共性，资产审批与命名版本留给 video。
- 3d-animation-short-generator/SKILL.md：画布产物、镜头身份与创意确认均为业务；不搬入 Base。其镜头表/分镜规则引用只影响视觉业务，未进一步展开。
- Qwen/plugin_manager/plugins/graph/skills/file_storage.py 和 task/loader.py：只参考严格结构检查、同目录原子写与 OS 锁的实际机制；不导入或复制 Task、Graph、RunStorage、PluginManager。

所有来源保持不变，不搬迁已有 Skill，不运行其 Vault 状态写入流程。

## 取舍

| 能力 | 首版决定与实际调用场景 |
| --- | --- |
| 路径/配置 | Workspace，供三个插件显式根目录与 JSON 配置读取；不引入配置发现/优先级框架 |
| JSON 原子写 | JsonStore，供独立机器状态（开发运行、同步游标、视频任务引用）；不是三个插件的强制业务存储 |
| 锁/并发 | save 内置稳定 sidecar flock + 文件字节摘要，保护跨脚本调用，免除插件手工配对锁与写入 |
| ID/时间/版本 | 只有 API/文件格式版本和并发摘要；业务 ID、时区、资产版本无足够一致语义，不实现 |
| 公共异常/结果 | BaseError、result_json，供各插件 Python 入口稳定返回机器可读结果 |
| 记录 CRUD | 不实现统一记录模型、查询、列表或状态机；只提供有保护的单 JSON 文件事务 |

相比直接公开任意 atomic_write，受管封装避免覆盖用户配置、Markdown 或其他格式。相比旧 RunStorage/Task 迁移，只保留文件级机制，公开面更小。受管 data 的业务 schema 由调用方判断；已被明确读取的合法受管文件可以更新，不处理业务级未知字段迁移。

实现范围：本目录 pyproject、src/plugin_base、tests、README/API/DESIGN，以及 Plugins/AGENTS.md 的 Base 职责与文档入口。根约定与旧源码不变，无业务插件代码、全局安装、提交、发布或交付目录。
