# easy-toolbox

通过官方 MCP Python SDK 的 Streamable HTTP 接口访问本机工作区。首次部署按[快速上手](../../README.md)运行向导。向导在本机配置目录保存 `config.json`，其中 `deployment` 记录连接方式与受保护路径凭据。请使用同一套 `setup` 入口运行和体检。

## 手工 Bearer 部署

仅用于能发送 Bearer 请求头的受信客户端。旧版 [配置模板](../../templates/config.example.json) 与向导配置独立。模板默认没有认证凭据，禁止直接发布到公网。请先按[环境说明](../../docs/environments/python.md)准备 Python，在代码仓根目录运行以下命令。

```sh
python -X utf8 scripts/init_config.py --alias main --root "~/Documents/my-project"
python -X utf8 scripts/run_easy_toolbox.py --check-only
```

启动前在仓库外设置 `server.auth_token`，使用足够长的随机值。再运行 `python -X utf8 scripts/run_easy_toolbox.py`。默认监听 `127.0.0.1:8765`，客户端访问 `/mcp` 并提供 Bearer 请求头。向导提供的路径认证仅适用于新版入口。

手工脚本支持 `--config`，服务端另支持 `--profile`。显式选项优先于 `GEMINI_CONNECTORS_CONFIG`。请为旧版和向导使用不同的本机配置目录，见[隔离说明](../../docs/guides/cloudflare-tunnel.md)。

## 工作区与权限

[完整示例](examples/easy-toolbox.example.json) 和[仓库模板](../../templates/config.example.json) 均使用 `version: 1`。请明确指定 `default_workspace`。调用工具时省略 `workspace` 会使用默认工作区，只有 `get_workspace_info` 在省略时列出所有工作区摘要。

| 工具 | 权限与行为 |
| --- | --- |
| `get_workspace_info` | 查看别名、权限、任务名、分支和脏标记 |
| `list_dir` | 默认深度 2，可选 1 至 4，最多 400 项 |
| `read_file` | 按 1 起算的行号读取 UTF-8 文本，按返回的 `start_line` 继续翻页 |
| `search` | 字面量默认忽略大小写，正则默认区分大小写，支持 `glob` 多模式与上下文 |
| `batch_edit_files` | 需 `write`，按顺序执行 1 至 50 项，空 `old_text` 仅新建文件 |
| `move_path` | 需 `write`，目标父目录须存在，不覆盖 |
| `delete_file`、`delete_folder` | 需 `write`，将目标移入外置备份目录 |
| `git_diff` | 查看跟踪文件差异，`staged` 切换至暂存区 |
| `git_commit` | 需 `git_write`，仅提交指定的 1 至 50 个文件，保留其他暂存内容 |
| `git_pull` | 需 `git_remote`，默认仅快进，预览会执行 `fetch` |
| `git_push` | 需 `git_remote`，仅推当前分支至上游，默认保护 `main` 和 `master` |
| `run_task` | 只能指定本工作区的任务名与可选超时，返回退出码、输出和耗时 |

默认注册前 10 个工具，按工作区逐次检查权限。任一工作区启用 `git_remote` 后会注册两个远端工具。任一工作区提供任务后会注册 `run_task`。示例中的 `status` 是一条固定的 `git status --short` 任务，故加载示例时共注册 11 个工具。

> [!important]
> 只接入可信仓库。Git 钩子和白名单任务以服务进程的本机权限运行，文件工具的路径限制无法约束这些程序。任务使用固定的 `command`、字符串数组 `args` 和工作区内的 `cwd`。请审查它们是否会写文件、访问网络或输出凭据。不同别名若指向相同或嵌套目录，需分别核查权限。

## 文件边界与恢复

- 建议使用以 `/` 分隔的相对路径。目录查询可用 `.`。禁止 `..`、越界路径、工作区内的符号链接、目录联接和多重硬链接。默认拦截所有 `.env.*`，包括示例文件，以及私钥、凭据文件和 `.git` 元数据。
- `protected_paths` 填写相对文件或目录路径，禁止文件工具修改和显式提交，移动或删除其上级目录也会被阻止。Git 拉取会更新整个工作树，开启远端权限前请单独评估。
- 编辑、移动、删除、提交、拉取和推送均支持 `dry_run`。推送预览会联系远端。批量编辑先在内存预演，失败索引从 0 起算。全部验证通过后，先备份已有文件，再逐文件原子替换。写入异常会尝试回滚，断电或其他进程同时写入时无法保证多文件事务。
- 备份默认位于 `~/.gemini-connectors/backups/<别名>/<时间戳>_<操作>/`。批量编辑返回的 `backup_path` 是目录，按原相对路径取回文件。删除返回的 `backup_path` 指向被移走的对象。恢复前先确认原位置没有新内容。移动可交换新旧路径撤回。
- 普通跨卷删除会先复制并核对大小，再删除源对象。含敏感项的目录只能在同卷整体移动，跨卷会拒绝操作并保留源目录。请将 `server.backup_dir` 设在所有工作区及程序仓库之外。
- 默认单文件上限为 2 MiB，单页 18,432 字节，单次输出 16,000 字符。单行超过页容量时返回错误。命令默认超时 60 秒，上限 300 秒。

## 开发验证

按环境说明准备 `pytest`、`pyright` 和 `ruff` 后，在仓库根目录执行以下命令。测试使用临时目录、本地 Git 远端和随机回环端口。

```shell
python -X utf8 -s -m pytest
python -X utf8 -s -m pyright
python -X utf8 -s -m ruff check
```
