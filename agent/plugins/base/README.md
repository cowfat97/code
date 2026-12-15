# Base 1.0

三个目录式 Codex 插件通过正常 Python import 使用的基础包。分发名 `plugin-base`，导入名 `plugin_base`；Base 不是第四个 Codex 插件。Python >=3.11，零运行时第三方依赖，当前文件操作仅支持 POSIX 本地文件系统。已验证的平台是 macOS / Python 3.11.15，其他系统尚未实测。

## 初始化与安装

Codex 安装插件不会自动安装 Python 依赖。调用插件脚本前，明确选择一个 Python 环境，并在仓库根目录运行：

```sh
python3.11 -m venv /tmp/plugins-env
/tmp/plugins-env/bin/python -m pip install -e ./Plugins/base
/tmp/plugins-env/bin/python -c 'import plugin_base; print(plugin_base.__version__)'
```

实际使用时可以把虚拟环境放到自行指定的持久位置。三个插件入口必须使用安装了 Base 的解释器，不修改 `sys.path`，不依赖目录相邻。业务插件可以启动时检查 `plugin_base.API_VERSION == 1`；后续依赖安装清单使用 `plugin-base>=1.0,<2`，不得写个人绝对路径。

## 构建 wheel

为避免构建后端在源码内产生 `build/` 等中间文件，复制到临时目录构建：

```sh
build_root=$(mktemp -d)
cp -R ./Plugins/base "$build_root/source"
python3.11 -m venv "$build_root/build-env"
"$build_root/build-env/bin/python" -m pip install build
"$build_root/build-env/bin/python" -m build --wheel --outdir "$build_root/wheels" "$build_root/source"
python3.11 -m venv "$build_root/check-env"
"$build_root/check-env/bin/python" -m pip install "$build_root/wheels/plugin_base-1.0.0-py3-none-any.whl"
```

把 wheel 复制到其他设备后，以该设备的 Python 环境安装；不需要源码仓库或其他插件。wheel 标签 `any` 不表示 Windows 文件操作已支持：API 1 在非 POSIX 上明确拒绝创建 Workspace。

## 使用与验证

完整公开契约和最小示例见 [API.md](API.md)，审计依据与取舍见 [DESIGN.md](DESIGN.md)。测试运行前先安装 Base，在仓库根目录执行：

```sh
PYTHONDONTWRITEBYTECODE=1 /tmp/plugins-env/bin/python -m unittest discover -s Plugins/base/tests -v
```

本次在 macOS / Python 3.11.15 实际完成 pip editable 安装、wheel 构建及干净环境安装；两种安装环境的 14 项契约测试均通过。独立只读评审发现的并发读取问题已修复并增加回归验证。

所有运行数据使用系统临时目录，无测试缓存写入源码。验证范围包含真实多进程竞争、进程退出释放锁、损坏/未知格式保护、路径边界、内容往返和修订冲突。原子失败测试在真实写入流程的 `fsync` / `replace` 边界注入 OS 错误，不用假存储替代实现。

## 版本承诺

首个冻结版本为包 `1.0.0` / `API_VERSION = 1` / 文件格式 `plugin-base/json-v1` / 返回格式 `api_version: 1`。1.x 保持本文和 API.md 中已公开签名、错误码及格式兼容；破坏性修改升主版本，不静默迁移或覆盖旧文件。下划线成员不属于公开 API。文件内容摘要是并发令牌，不是业务版本号；不承诺跨格式或重新序列化后保持摘要。

Base 不定义任务状态机，不执行命令或模型调用，不包含 HTTP/MCP 服务、插件管理器、模板、提示词或账号配置。
