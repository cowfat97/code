# Video 0.1.0

Codex 目录式插件：2D / H3 Ref2VA 生产准备、逐镜任务恢复和片段验收。终点是**逐镜片段包**；不包含完整剪辑、独立配音/BGM、网格/骨骼/Blender、云盘或发布。

Codex 负责创作与现有 ComfyUI 工具调用；Python 只处理配置、版本、引用和任务台账，没有网络客户端、生成器或默认服务。不能把提示词、工具回执、文件存在或模拟测试称为正式媒体交付。

## Python 与 Base 初始化

需要 macOS/POSIX 本地文件系统、Python **3.11**，以及正常安装的 `plugin-base>=1.0,<2` / API 1。Codex 安装插件不会安装 Python 依赖。不要使用源码目录注入或修改 Python 导入路径。

在已明确选择的虚拟环境中安装 Base，例如从仓库根运行（路径变量由调用方设置）：

```sh
python3.11 -m venv "$VIDEO_ENV"
uv pip install --python "$VIDEO_ENV/bin/python" ./Plugins/base
"$VIDEO_ENV/bin/python" -B -c 'import plugin_base; print(plugin_base.__version__, plugin_base.API_VERSION)'
```

这里的 `./Plugins/base` 只用于安装；实际插件运行不要求 Base 与 video 相邻。也可安装单独提供的 Base wheel。插件自身不要求成为 Python 分发包，不自动下载依赖或模型。运行时始终使用选定解释器的绝对路径。

以下示例显式设置 `VIDEO_PYTHON`（解释器）、`VIDEO_PLUGIN_ROOT`（本插件目录）、`VIDEO_PROJECT_ROOT`（已有项目目录）。它们是调用者的 shell 变量，不是自动发现机制。所有运行输入/输出必须位于项目目录或明确配置的媒体目录，不能写到插件源码中。

```sh
"$VIDEO_PYTHON" -B "$VIDEO_PLUGIN_ROOT/scripts/video.py" --help
"$VIDEO_PYTHON" -B "$VIDEO_PLUGIN_ROOT/scripts/video.py" --root "$VIDEO_PROJECT_ROOT" init --config config.json
"$VIDEO_PYTHON" -B "$VIDEO_PLUGIN_ROOT/scripts/video.py" --root "$VIDEO_PROJECT_ROOT" status
```

## 配置

复制 `config.example.json` 到项目目录，创建其中的 `output_root` 目录。root 必须已有，脚本不创建目录。output_root 可为相对项目根的目录或显式绝对目录。根路径本身解析后固定；受管文档/媒体路径拒绝 `..`、软链接、硬链接和非普通文件。

`service:null` 允许完成生产准备；reserve 会明确失败。真实服务配置形状为：

```json
{
  "tool": "comfyui",
  "target": "http://127.0.0.1:8188",
  "execution": "local",
  "model": "H3",
  "allowed_nodes": []
}
```

target 必须与实际工具目标一致，不能包含用户名、密码、查询串或 fragment。execution 只能是 local 或 paid；unknown 不算免费。allowed_nodes 填入实际工作流中逐项审计过的节点类；空列表不能提交任何图。不预置不明模型文件名、节点 ID 或伪工作流。

初始化时保存配置快照。尚无任务时，可编辑原配置，再显式调用 `configure` 接受修改；项目 ID 和 output_root 不可借此改变。已有任务后配置冻结，修改会报 config_changed：恢复原配置，在原目标查询任务。服务迁移不在首版范围，不能为了恢复而静默切目标。

配置和输入 JSON 通过 Base 读取，拒绝未知字段、重复 JSON 键、NaN/Infinity 等。密钥只在外部工具环境中管理；配置、工作流文件、回执、批准说明均不得填写密钥、Authorization 头或原始异常响应。脚本不保存外部 traceback。

## 文件和状态所有权

`video-state.json` 为 Base 受管文件，每次命令采用最近一次 revision 保存；冲突/锁忙时重新读取，不能无条件覆盖。状态为单文件事务；文档和媒体不是跨文件事务的一部分。先保留新文件，再登记，恢复时核对未登记文件和缺失引用。不要让编辑器手改 state；未知格式不自动迁移。

记录版本是业务序号，与 Base revision 无关。每个 id 的版本只追加；新版本必须使用新路径。原文件被外部编辑时摘要不匹配，下游被标为 needs_review。status 每次重新检查实际文件；不改变原验收历史，失效与验收状态分别展示。

Base 的锁/原子性只适用于同一 POSIX 本地文件系统上的协作写入者；不要把跨设备云盘同步当作互斥锁，也不要让外部编辑器同时重写 state。

## 创作记录与镜头

创作模板位于 `templates/`。先采用 `brief → script → character/scene → reference/storyboard → prompt` 的依赖顺序。

record 的输入是项目内普通 JSON，例如 `record-hero-v1.json`：

```json
{
  "id": "hero",
  "kind": "character",
  "path": "docs/hero-v1.md",
  "space": "project",
  "depends_on": [{"id": "script", "version": 1}]
}
```

kind 只接受 brief、script、character、scene、reference、storyboard、prompt。space 为 project 或 output，path 相对此空间的根。reference 登记实际媒体文件；其他类型登记实际创作文档。来源、授权、固定事实等放在版本化资产卡中，不伪造远端可用性。depends_on 列出实际依赖的精确版本；根 brief 可以为空数组。

```sh
"$VIDEO_PYTHON" -B "$VIDEO_PLUGIN_ROOT/scripts/video.py" --root "$VIDEO_PROJECT_ROOT" record --spec record-hero-v1.json
"$VIDEO_PYTHON" -B "$VIDEO_PLUGIN_ROOT/scripts/video.py" --root "$VIDEO_PROJECT_ROOT" approve --id hero --version 1 --reviewer "user:当前确认依据"
```

approve 仅在用户已确认对应内容后调用。新版本保留同一 ID，文件改为 hero-v2.md；不要覆盖 hero-v1.md。依赖旧版本的记录和镜头需要新版本，重复 approve 不能清除旧引用失效。

shot 的输入形状如下；这只是结构示例，引用记录和服务输入必须先真实存在：

```json
{
  "id": "SH01",
  "duration_seconds": 5,
  "frames": 122,
  "fps": 24,
  "width": 1344,
  "height": 768,
  "seed": 42,
  "steps": 25,
  "inputs": [
    {"id": "script", "version": 1},
    {"id": "hero", "version": 1},
    {"id": "room", "version": 1},
    {"id": "ref", "version": 1},
    {"id": "board", "version": 1},
    {"id": "prompt", "version": 1}
  ],
  "references": [
    {"label": "<Picture 1>", "asset": {"id": "ref", "version": 1}, "service_input": "inputs/approved-ref-v1.png"}
  ]
}
```

inputs 包含且不重复引用 script、character、scene、reference、storyboard、prompt；script、storyboard、prompt 各一份。可以有多角色/场景/参考记录。references 的 asset 必须是 inputs 中的 reference。service_input 是已核验的服务输入名，不代表脚本会自动上传。上述参数来自来源中的示例，**不代表当前服务已验证支持**。

duration_seconds 是计划保留时长，不得超过 frames/fps；每镜之和必须与 config.target_seconds 一致，reserve 才可执行。镜头顺序按首次登记顺序，修订保留位置。首版没有删除或重排入口，拆并镜等结构变化宜新建项目计划，不手改 state。

prompt 对应 UTF-8 文本，按 `references/h3-ref2va.md` 使用六段 Ref2VA 字段。脚本检查字段顺序和非空、输入标签、主体标签定义、镜号与切镜时间；不判断人物魅力、剧情因果或是否真的保持参考主体。

```sh
"$VIDEO_PYTHON" -B "$VIDEO_PLUGIN_ROOT/scripts/video.py" --root "$VIDEO_PROJECT_ROOT" shot --spec SH01-v1.json
"$VIDEO_PYTHON" -B "$VIDEO_PLUGIN_ROOT/scripts/video.py" --root "$VIDEO_PROJECT_ROOT" approve-shot --id SH01 --version 1 --reviewer "user:当前确认依据"
```

## 任务预留、服务证据和生成

正式调用先读取 `skills/video-generate/SKILL.md`。ComfyUI 服务/模型/节点及实际素材必须可用；工具不足、凭据缺失或未知收费性质时明确失败，不造假。

Python 不调用生成服务。Codex 先审计实际 API 图并保存到项目内独立运行文件，如 `runs/SH01-first.json`，再从真实只读工具检查整理 preflight JSON：

```json
{
  "source": "comfyui",
  "target": "http://127.0.0.1:8188",
  "ready": true,
  "workflow_sha256": "运行文件实际字节的64位SHA-256",
  "checked_inputs": true,
  "checked_nodes": true,
  "checked_model": true,
  "execution": "local"
}
```

每次提交都做新检查；ready=false 返回 service_unavailable。checked_inputs 包括图内提示词、全部输入文件与当前批准版本、参数和输出路径逐项一致；checked_nodes 包括保存节点与费用性质。脚本只能检验证据的结构和目标/摘要一致，不能认证调用方是否真的检查过服务，更不能认证任意节点的收费性质。

```sh
"$VIDEO_PYTHON" -B "$VIDEO_PLUGIN_ROOT/scripts/video.py" --root "$VIDEO_PROJECT_ROOT" reserve --shot SH01 --request runs/SH01-first.json --evidence checks/SH01-first.json --attempt first --authorization "user:此次生成授权依据"
```

图内输出名前缀使用独立的 ASCII `项目_镜号_attempt`，与其他任务不重名。**仅 ok:true 且 action=submit_once 时**，Codex 向配置目标 enqueue 该摘要对应的图一次。返回 recover_only、错误或无响应时禁止 enqueue。把 prompt_id 立即写回：

```sh
"$VIDEO_PYTHON" -B "$VIDEO_PLUGIN_ROOT/scripts/video.py" --root "$VIDEO_PROJECT_ROOT" submitted --task TASK-0001 --prompt-id "真实工具返回ID"
```

相同 attempt 的重复 reserve 只能恢复；不同 attempt 在同镜仍有 submitting/running 时被阻止，包括旧镜头版本的在途请求。待验收/已验收结果须先处理或新建镜头版本；失败/取消后重试必须新 attempt，额外传 `--retry-of TASK-0001`。收费重试仍须对应授权。

### 查询与中断

先对任务保存的 target 和 prompt_id 查询队列/历史，再整理普通 JSON 回执：

```json
{"source":"comfyui","target":"http://127.0.0.1:8188","prompt_id":"实际ID","state":"completed"}
```

`observe --task TASK-0001 --receipt receipts/TASK-0001.json` 接受 pending、running、completed、failed、cancelled、not_found、unavailable。pending/running 对应台账 running；completed 对应 pending_review。not_found/unavailable 只登记观察，不解除在途保护；原始异常文本不要复制到回执。

预留已保存但 prompt_id 丢失时，核对原工具响应、队列和历史。找回精确 ID 后 submitted；无法确定则保留 submitting。人工明确确认未提交，才可使用以下 reconcile 回执：

```json
{"target":"http://127.0.0.1:8188","confirmed_not_submitted":true,"reviewer":"user:人工核对依据"}
```

`reconcile --task TASK-0001 --receipt receipts/reconcile.json` 将该预留记为 cancelled，允许显式重试。普通网络错误、服务重启或历史为空不能替代人工确认。Base 若返回 durability_error，先重新 load 判断是否已写入；绝不能假定预留未保存。

### 取消

`cancel --task TASK-0001` 只登记 cancel_requested，不做外部取消，也不把状态变成 cancelled。Codex 核对同一目标和 ID 的单任务取消能力；禁止清全队列、释放全局显存或重启服务。当前 ComfyUI running cancel 工具会升级释放显存，本插件不默认授权使用；不能安全取消时报告限制。核实停止后 observe cancelled；若完成先发生，observe completed。

## 产物与人工验收

取得具体任务输出后，保留到 output_root 下独立新路径：

```sh
"$VIDEO_PYTHON" -B "$VIDEO_PLUGIN_ROOT/scripts/video.py" --root "$VIDEO_PROJECT_ROOT" attach --task TASK-0001 --file demo_SH01_first.mp4
```

正式 attach 需要 PATH 中有 ffprobe；本插件不自动安装。它实际计数视频帧，检查尺寸、平均帧率、视频流时长和 require_audio，记录文件摘要。缺少可计数帧或有效视频流元数据时明确失败，不用更长的音轨/容器时长掩盖画面不足。它不宣称逐帧画面质量、口型或内容检查通过。

Codex 向用户预览实际媒体，说明镜号和版本。用户观看批准后才能 `accept --task TASK-0001 --reviewer "user:观看确认依据"`；拒绝则 `reject` 使用相同参数。技术通过不能替代审美确认。片段修改或上游更新会使旧批准 needs_review，旧文件和批准记录仍保留。

`index` 仅当当前每镜都存在新鲜、已验收、非模拟片段时输出 JSON 索引。包括产物路径、SHA-256、技术信息和保留时长；不写文件、不覆盖历史。需要落盘时由调用方另存新文件。索引 complete=true 仅表示逐镜片段包完整，不是完整剪辑成片。

`reserve --simulation` 只用于明确标注的接口测试；它不会生成任何东西。模拟 attach 跳过 ffprobe，产物始终标记 simulated。`index --include-simulated` 只表示模拟闭环验证，不能正式交付，也不能解锁真实生成的样片闸门。

## 错误与验证边界

CLI 返回 Base result_json 信封，成功退出 0，失败非 0。base_missing、python_version、invalid_config、config_changed、needs_review、duplicate_task、attempt_conflict、retry_required、sample_required、service_unavailable、invalid_receipt、invalid_workflow、secret_in_request、dependency_missing、invalid_media、incomplete 为业务错误；Base 的 conflict/locked/durability_error 等保留原语义。`--help` 为普通帮助文本。

技术验证与当前未运行项见 [VALIDATION.md](VALIDATION.md)，来源审计见 [AUDIT.md](AUDIT.md)，实施恢复见 [PLAN.md](PLAN.md)。不自动提交、推送、发布或打包。

## Codex 目录式安装

根 plugin.json 采用官方当前 Agent Plugins schema，Skills 从根 skills/ 发现；Codex 兼容旧布局并非本版依赖。没有 MCP/HTTP 服务或空适配器。[官方规范](https://developers.openai.com/plugins/build/plugins)

本轮不改用户插件目录和 marketplace。明确安装目标与权限后，将本目录作为本地 marketplace 的 source.path，安装缓存副本，再在新聊天验证 video 技能的发现与脚本调用。目录结构通过不等于宿主已发现；安装到缓存也不会安装 Base。更新源码后须刷新实际安装副本再验证。
