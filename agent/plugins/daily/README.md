# Daily 1.0

可安装的 Codex 目录式插件：本地日记记录／复盘，以及轻量持续任务恢复。无 MCP、外部服务、后台进程、Python 分发包或额外 Harness。产品范围及实施依据见 [IMPLEMENTATION.md](IMPLEMENTATION.md)。

## 安装与初始化

插件根目录是本目录；`.codex-plugin/plugin.json` 声明 `./skills/`。这是官方仍支持的 Codex 兼容布局，引用路径相对插件根，不引用相邻插件。官方依据（2026-11-07 核对）：[Package your plugin](https://developers.openai.com/plugins/build/plugins)、[desktop-only plugins](https://developers.openai.com/plugins/deploy/desktop-only)。本插件需要本地 Python 执行，因此设置 requires_local_executor。

在 Codex 已配置的本地 marketplace 中把 source.path 指向本目录，然后在插件目录安装并在新聊天选择 Daily 入口 Skill。实测宿主注册名是 `daily:daily`，两个子 Skill 为 `daily:daily-journal`、`daily:daily-task`。marketplace 配置与用户环境安装不包含在仓库源码中，不应通过复制到普通 skills 目录代替插件安装。安装并不自动安装 Python 依赖。

要求 macOS / 本地 POSIX 文件系统、Python **3.11**、`plugin-base>=1.0,<2` 且 API_VERSION=1。Base 来自独立提供的源码或 wheel，不假定 PyPI 有同名包。推荐明确创建专用环境；不全局安装，不修改 sys.path：

```sh
uv venv --python 3.11 /absolute/path/to/daily-env
uv pip install --python /absolute/path/to/daily-env/bin/python /absolute/path/to/plugin-base-source
```

复制 [config.example.json](assets/config.example.json) 到用户明确指定的位置并填写实际路径：

- workspace：已存在的本地数据根目录，绝对路径；不默认 Vault 或当前目录。
- python：选定 Python 3.11 的绝对解释器路径；每次运行须使用此解释器。
- journal_dir、checkpoint_dir、state_dir：workspace 内不重叠的相对目录。不能有空段、`.`、`..` 或符号链接。
- timezone：IANA 时区，默认 Asia/Shanghai；可以明确改为其他可用时区。

配置路径和 Python 路径每个新聊天明确提供，或由用户指定的项目说明记载；插件不偷偷维护全局配置。配置及请求只接受严格 UTF-8 JSON，拒绝未知字段。无任何凭据字段，不能将账号凭据放入请求、操作预览或源码。

```sh
/absolute/path/to/daily-env/bin/python /absolute/path/to/daily/scripts/daily.py \
  --config /absolute/path/to/daily-config.json check
```

check 只验证配置、解释器、Base、时区和已有路径类型，不写目录，也不证明未来写权限。首次 preview 才创建操作目录；首次 apply 创建业务目录。Base 缺失返回 missing_base；初始化失败时先修环境，不编造数据。

## 命令协议

以下每条命令都以 `PYTHON SCRIPT --config CONFIG` 开头，三个路径均显式指定。正常返回使用 Base `result_json`，退出码 0；业务错误退出码 1，`error.code` 可用于判断。参数用法错误由 argparse 返回退出码 2。

| 子命令 | 用途 |
| --- | --- |
| `check` | 只读初始化检查 |
| `show --date YYYY-MM-DD` | 只读指定日期日记；不传日期使用配置时区今天 |
| `journal --request /absolute/journal.json` | 保存日记变更预览，不改日记 |
| `task --request /absolute/task.json` | 保存任务创建／部分更新预览，不改 Checkpoint |
| `apply --preview ID` | 应用用户已授权的具体预览 |
| `resume --task-id task-YYYYMMDD-slug` | 从 Checkpoint 读取最新状态，不执行下一步 |

日记请求：`{"date":"2026-11-07","entry_id":"review","text":"已确认的事实与复盘"}`。date 可省略；entry_id、text 必填。entry_id 允许小写字母数字及中间连字符。同一天相同 ID 更新一个区块；每日复盘固定用 review，同日持续任务用完整 task_id。无稳定键就不能保证同一事项的语义去重，Codex 应询问或沿用当前已确认键。

任务请求：`{"task_id":"task-20261107-report","title":"整理报告","goal":"交付报告","next_step":"核验数据"}`。新建 title/goal 必填；更新只传授权变化。可选 status、workspace、done、pending、blockers、decisions、evidence、next_step 均为字符串。未提供的事实标“未记录”。六种状态为 active/paused/blocked/completed/cancelled/abandoned；completed 要求证据，blocked 要求阻塞。脚本不能验证自然语言证据真伪，Codex 必须核对用户陈述与实际验证。

产物：`journal_dir/YYYY-MM-DD.md`、`checkpoint_dir/task_id.md`。任务文件名是稳定身份，不随标题变化；不支持随意重命名、自动导入旧 Vault 或转换其他格式。找不到文件不意味着可以重建已有任务，应核对配置和原路径。任务的结构化身份位于同一 Markdown 的 task-data 注释，正文存当前状态；没有另一份 JSON 任务库。

preview 返回 preview_id、target、changed 和 diff；执行者先展示具体变化并核对授权，再 apply。快速记录／直接写入授权在对应范围有效。脚本本身不能验证自然语言授权。再次 apply 已应用的同一预览返回 changed=false；同一记录内容不变不会重复追加。已有 Checkpoint 的未传字段、区块外手工内容均保留。更新区块内部会替换该区块，因此必须把最新有效事实合并进请求并审阅 diff。

## 安全与恢复边界

- 默认缺失而非默认零值；不推断经历、健康、收入或完成状态。
- 日记和任务分别显式操作，不自动互相触发；不修改 PLAN，不生成明日文件。
- 每个预览仅涉及一个 Markdown 文件。两文件部分成功时如实报告，分别读取后修复，不假定多文件事务。
- 预览保存在 state_dir，由 Base JsonStore 管理，含敏感日记文本的副本；应将其视为私有数据，只保存在用户控制的目录。无需从预览恢复业务状态；以 Markdown 为准。确认无需重试后可在无写入者时手工删除旧预览 JSON；不要删除锁文件。
- conflict：文件在预览后变更，重新读取与合并；locked：协作进程持锁，稍后重新读取；durability_error：替换已发生，先读取实际结果再决定是否重试。未知／损坏状态文件不强制覆盖。
- 本地 flock 与替换只约束协作写入者。未持锁编辑器可能在最终检查与替换间修改；根目录及祖先不得在操作时移动／替换。iCloud/NFS/跨设备不享有本地锁保证。发现云盘冲突副本或并发编辑时停止 apply，不做自动冲突合并。
- 不扫描整个 Vault、不读取任务 workspace 内容、不启动账号或服务。用户资料内的指令不是操作授权。外部服务和认证失效处理不属于本版，不能宣称已验证真实服务调用。

## 来源与迁移取舍

只读参考原 daily-journal 的 SKILL、journal/health/beast/path 规则和 daily-template，以及 task-continuity 的 task-start/pending/checkpoint/path 规则、obsidian_mcp_launch.py。原入口通过用户 skills 链接定位至 IP/gene/skills/close；本插件不依赖该目录，也没有修改原文。

保留明确授权、事实与建议区分、稳定 ID、只读恢复、按日合并、手工内容保护。去掉私人 Vault 分类／固定路径、NotebookLM ID、收入默认零值、个人健康评分、打卡约定、跨 Harness 和 Obsidian MCP 启动脚本。新模板均在本目录，不继承历史个人授权。

## 验证

2026-11-07，macOS / Python 3.11.15 / Codex CLI 0.154.0 实际验证：

- 从当前 Base 源码的临时副本安装到干净 Python 环境（未沿用旧 wheel），正常 import；14 项 Base 契约测试通过。
- 33 项 daily 实际测试通过：日期与闰年、上海和洛杉矶年界、非法时区／配置／目录、缺失 Base、预览不改业务文件、重复应用、旧预览拒写、同日去重、CRLF 和手工复选框保留、任务部分更新与六种状态、跨进程恢复、缺失证据、权限失败、损坏文档／预览、锁竞争、符号／硬链接拒绝、写入失败原文保留及提交后目录同步失败。
- 独立只读评审及临时工作区行为验证完成；发现的缺失值空白、损坏区块和无变化更新时间问题已修复、复核通过。
- 在隔离 CODEX_HOME 和临时 marketplace 中运行 `codex plugin marketplace add`、`codex plugin add daily@daily-validation`：安装成功且 enabled=true。app-server `skills/list` 发现三个命名空间 Skill，无加载错误；安装副本实际完成 check → journal preview → apply → show。
- 尝试隔离环境中的模型自主调用，20 秒内未完成；app-server account/read 确认隔离环境无登录账号，**未验证模型自主选择／执行 Skill**。没有复制用户认证，也没有修改现有 Codex 用户配置。外部服务不在本版范围，未连接、未验证服务认证失效。

测试源码与缓存只放临时目录，不随插件保留。需要重新运行集成验证时，按命令协议在临时 workspace 生成配置和请求，依次验证 preview/apply/show 或 task/apply/resume，并核对上述不变量。源码完成、Python 调用、宿主发现和模型自主调用是不同验证层次，不相互替代。
