# 公共 API 1

统一从 `plugin_base` 导入：`API_VERSION`、`BaseError`、`Workspace`、`JsonStore`、`Snapshot`、`result_json`。`__version__` 为包版本字符串 `1.0.0`。本页是三个插件接入依据。

## 工作范围与配置

```python
Workspace(root: str | pathlib.Path)
Workspace.read_json(relative: str | pathlib.Path) -> Any
```

`root` 必须是调用方明确提供的已有目录，初始化时转为绝对路径；不推断 Vault、当前项目或配置目录，不读取环境变量。相对 root 按初始化时 cwd 解析。root 自身的链接会在初始化时解析，之后禁止其内部各级目录、目标文件使用符号链接；文件也不允许硬链接、目录、FIFO 等。每次操作通过目录描述符逐级打开父目录，拒绝绝对路径、`..`、空路径、NUL 以及 `.plugin-base-` 开头的保留组件。不会自动创建父目录。

`read_json` 用于插件显式选择的配置路径；返回独立的 JSON 值（对象/数组/字符串/数值/布尔/null），不保存或重写配置。只接受 UTF-8、字符串对象键、无重复键、有限数值和有效 Unicode；BOM、NaN/Infinity、非法编码、损坏 JSON 被拒绝。不处理 YAML、Markdown、模板或密钥。业务插件自行验证配置字段与必填项。

## 状态保存

```python
JsonStore(workspace: Workspace)
JsonStore.load(relative: str | pathlib.Path) -> Snapshot
JsonStore.save(relative: str | pathlib.Path, data: Any,
               *, expected_revision: str | None) -> Snapshot
Snapshot(data: Any, revision: str)  # frozen dataclass，data 中的容器仍可修改
```

插件可用它保存开发运行元数据、日常同步游标、视频生成输入/产物引用等独立 JSON 状态，不用于重写用户的日记、剧本或 Checkpoint Markdown。状态的身份可直接由相对文件名决定；业务 ID、日期、审美版本、状态字段由插件定义。

`load` 只接受受管格式，返回载荷和原始文件字节的 SHA-256 小写十六进制摘要；读取是原子替换文件的完整快照，无需持有写锁。缺失文件不会返回隐含默认值。

`save` 的载荷仅接受 JSON 原生类型（dict/list/str/int/float/bool/None）；拒绝 tuple、自定义对象、非字符串键、循环、非有限数值，避免往返转换丢失含义。`expected_revision=None` 表示**仅创建**；更新必须显式传递最近一次 `load` 或 `save` 的 revision。版本不存在、已改变或创建目标已存在时返回 `conflict`。合法受管文件被手工改动（包括空白变化）也会改变修订。未知/未来格式或损坏文件在版本比较之前被拒绝，不提供强制覆盖或自动迁移。

保存格式（严格两个顶层字段，顺序不属于契约）：

```json
{"format": "plugin-base/json-v1", "data": {"cursor": 1}}
```

输出为 UTF-8、两空格缩进、末尾换行；数据内容往返一致，但不会保留历史 JSON 排版。文件权限为 `0600`，更新也重新使用此权限。无 ID/时间自动注入，不会污染业务数据。内容相同可能返回相同修订。

所有 save 自动使用同目录 `.plugin-base-<文件名SHA256>.lock` 进行非阻塞排他 `flock`，锁忙返回 `locked`；持有期间检查旧文件并提交。锁文件永久保留为空文件，禁止在任何写入者可能运行时删除；OS 在进程结束时释放锁。锁不是独立公开 API。

临时文件位于同一父目录：写入、flush、文件 fsync 后，创建和更新均使用原子 replace，目标存在性与修订检查由同一写锁保护。提交后 fsync 父目录。提交前写入/同步/替换失败时原内容保留并清理临时文件；进程被强杀可能遗留保留前缀临时文件，Base 不自动扫描删除它们。提交后目录同步失败返回 `durability_error`，此时新内容已可见，必须重新 load，不可假定未保存。读写错误不会伪装为成功。

## 异常与返回值

```python
BaseError(code: str, message: str)  # Exception；.code 和 str(error)
result_json(data: Any = None, *, error: BaseError | None = None) -> str
```

库不打印、不记日志、不捕获所有异常；预期的数据、路径和存储错误为 `BaseError`。OS 原因保留在异常链，默认返回消息不包含文件内容、私人路径或底层错误。编程错误（例如传入错误 workspace 类型）不保证转换；`result_json(error=非BaseError)` 抛 `TypeError`。

| code | 含义与处理 |
| --- | --- |
| `invalid_path` | root 无效、越界、保留名或非普通文件；修正路径 |
| `not_found` | 目标或父目录缺失；明确创建父目录或处理初次状态 |
| `io_error` | OS 读写/权限/链接打开等失败；检查环境，不假定成功 |
| `invalid_json` | 载荷非法或文件损坏；保留原文，修正/人工恢复 |
| `unknown_format` | 不是受管 v1 文件；不要覆盖 |
| `invalid_revision` | 不是 64 位小写摘要或 None；使用返回的令牌 |
| `conflict` | 状态已改变；重新读取并按业务决定合并 |
| `locked` | 其他协作写入者持锁；稍后重试并重新加载 |
| `durability_error` | 已替换但目录持久化失败；先重新加载 |
| `unsupported_platform` | 当前非 POSIX；API 1 不支持 |

`result_json` 返回 JSON 字符串（带末尾换行），不负责 stdout 或退出码：

```json
{"api_version":1,"ok":true,"data":{"cursor":1},"error":null}
```

失败为 `ok:false, data:null, error:{"code":"conflict","message":"..."}`。错误存在时忽略 data；不会序列化 traceback/异常链。插件入口自行用成功退出码 0、失败非 0；自定义 BaseError 的 message/data 由调用方负责脱敏，Base 不猜测或过滤任意字符串中的密钥。

## 最小示例

```python
from pathlib import Path
from plugin_base import BaseError, JsonStore, Workspace, result_json

# 由入口参数提供，调用方事先创建目录；示例不绑定机器路径。
def update_cursor(root: Path) -> str:
    store = JsonStore(Workspace(root))
    try:
        try:
            current = store.load("sync.json")
        except BaseError as error:
            if error.code != "not_found":
                raise
            current = None
        saved = store.save(
            "sync.json", {"cursor": 1},
            expected_revision=current.revision if current else None,
        )
        return result_json(saved.data)
    except BaseError as error:
        return result_json(error=error)
```

## 边界

实际验证为 macOS 本地文件系统 / Python 3.11.15；Linux 未实测，Windows 明确不支持。NFS、云盘跨设备同步、iCloud 冲突副本不享有此锁/原子性承诺。锁仅约束使用同一协议的写入者；文件摘要能发现保存前的手工变更，但不可能与不持锁的外部编辑器实现原子 compare-and-swap，最终检查后到 rename 之间的外部修改不能保证被检测。业务插件不可允许编辑器与 save 同时改同一状态文件。

根目录及祖先目录应由调用方控制，不能在操作期间被外部进程移动/替换；本库不是对恶意同账号进程的安全沙箱。不限制文件大小，也不针对不可信巨型 JSON 提供资源隔离。JSON 文件只承诺单文件事务，不提供多文件事务、历史版本、自动备份或业务 schema 校验。
