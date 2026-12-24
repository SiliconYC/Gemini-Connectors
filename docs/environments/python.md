# Python 环境与开发验证

## 普通安装

项目要求 Python 3.11+、标准库 venv 和 Git。Windows 推荐使用包含 Python Launcher 和 `pythonw.exe` 的完整安装，Linux 发行版有时需要另装 `python3-venv`。本机已有满足条件的 Python 时无需安装 Conda。

运行 `.\scripts\setup.ps1 init --help` 或 `sh scripts/setup.sh init --help` 可以离线查看参数，不会创建环境或读取现有配置。若 Windows 的脚本执行策略限制 PowerShell 文件，可直接运行 `py -3 -I -B -X utf8 scripts/bootstrap.py init`，无需修改系统策略。

[Windows 入口](../../scripts/setup.ps1)和[终端入口](../../scripts/setup.sh)使用 [bootstrap.py](../../scripts/bootstrap.py) 在用户配置目录下创建 `runtime` 虚拟环境。首次运行 `init`、`team` 或仓库专用的 `admin` 命令时按 [requirements.txt](../../requirements.txt) 安装 MCP 2.x 及其依赖。再次运行会比较依赖清单摘要。依赖变化后用个人模式 `init` 或团队模式 `team join` 重新准备环境并更新自启。`admin` 命令只加载仓库内的管理脚本，员工的服务进程和 wheel 不包含管理员程序。请不要把虚拟环境、日志、配置、下载的客户端或密钥复制到代码仓。

## 已有 Python 环境

可在自行维护的隔离环境中安装运行依赖，用 `python -X utf8 scripts/connector.py` 替换平台入口。管理命令会记录实际解释器路径，需保证它在用户登录后仍能访问。

```sh
python -X utf8 -m pip install -r requirements.txt
python -X utf8 scripts/connector.py --help
python -X utf8 scripts/connector.py init --help
```

## 开发与发布检查

在仓库根目录使用独立开发环境。运行 Worker 测试或维护者发版时另需 Node.js 22+，只用内置测试框架，无需 npm 安装。员工与管理员日常使用不需要 Node。不要让测试依赖进入服务的运行环境。测试使用临时工作区、临时 Git 仓库、模拟厂商响应和随机回环端口，不注册系统自启。

```sh
python -X utf8 -m pip install -r requirements.txt pytest pyright ruff
python -X utf8 -m pytest
node --test services/team-provisioner/worker.test.mjs
python -X utf8 -m pyright
python -X utf8 -m ruff check .
python -X utf8 -m ruff format --check .
python -X utf8 scripts/audit_public.py
python -X utf8 scripts/audit_public.py --history
```

将需要额外排除的组织名、个人名、域名等通过临时环境变量 `GC_AUDIT_TERMS` 传入，多个值用逗号分隔，不要把实际词表提交到仓库。默认检查工作树、未跟踪文件以及被忽略的本机敏感文件。`--history` 检查本地所有引用可达的历史文件版本。命中时返回非零状态，只显示文件、行号和规则名。

工作树通过不代表旧提交、作者元数据、远程引用或外部附件可公开。发布前人工核查授权、历史和制品。历史含内部信息时，可从审核后的提交导出干净快照，另建公开仓库。不要直接发布旧历史。

## 维护者发版

在 `main` 分支的独立 Python 3.11+ 开发环境运行，先提交代码和文档，确保没有其他未提交改动。首次安装工具，然后同步远端和所有标签。

```sh
python -m pip install -r requirements.txt pytest pyright ruff build "setuptools>=77" wheel
git pull --ff-only origin main
git fetch origin --tags
```

在 [RELEASE_NOTES.md](../../RELEASE_NOTES.md) 的注释下写本次要点，建议每条一行。仅保存，不要自行暂存。预览不会写文件。确认后再执行正式发布。

```sh
python -X utf8 scripts/release.py preview
python -X utf8 scripts/release.py publish
```

- 本地日期与[累计历史](../../CHANGELOG.md)决定版本。每次追加一个版本，R 后的序号从 1 开始，跨天和跨年不清零。Git 标签、MCP 和 CLI 使用展示版，Python 包使用四段数字，例如 `2026-12-24-R1` 对应 `2026.12.24.1`。配置中的 `version` 表示配置格式，独立于软件版本。
- 若要先在本机验收，可在预览后运行 `python -X utf8 scripts/release.py prepare`，此时只生成历史和版本模块。重启服务并运行 `doctor` 后再执行 `publish`，不会重复归档。
- 正式发布会校验本地及远端版本标签、脱敏、测试、类型、格式、源码包与 wheel。门禁通过后清空草稿，提交版本文件，创建带注释的标签并原子推送 `main` 和该标签。GitHub Release 页面可在推送后基于该标签另行创建。
- 门禁失败时保留草稿。若要改写要点或跨日重新准备，先确认 `CHANGELOG.md` 和 `shared/version.py` 中只有未发布的自动生成内容，再用 `git restore --worktree -- CHANGELOG.md shared/version.py` 恢复两份生成文件。若提交及标签已生成、仅推送失败，修复网络或权限后运行 `python -X utf8 scripts/release.py retry`。不要移动已发布标签。
