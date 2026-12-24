# Python 环境与开发验证

## 普通安装

项目要求 Python 3.11+、标准库 venv 和 Git。Windows 推荐使用包含 Python Launcher 和 `pythonw.exe` 的完整安装，Linux 发行版有时需要另装 `python3-venv`。本机已有满足条件的 Python 时无需安装 Conda。

运行 `.\scripts\setup.ps1 init --help` 或 `sh scripts/setup.sh init --help` 可以离线查看参数，不会创建环境或读取现有配置。若 Windows 的脚本执行策略限制 PowerShell 文件，可直接运行 `py -3 -I -B -X utf8 scripts/bootstrap.py init`，无需修改系统策略。

[Windows 入口](../../scripts/setup.ps1)和[终端入口](../../scripts/setup.sh)使用 [bootstrap.py](../../scripts/bootstrap.py) 在用户配置目录下创建 `runtime` 虚拟环境。首次运行 `init` 时按 [requirements.txt](../../requirements.txt) 安装 MCP 2.x 及其依赖。再次运行会比较依赖清单摘要。依赖变化后先执行 `init` 重新准备环境，然后更新自启。请不要把虚拟环境、日志、配置、下载的客户端或密钥复制到代码仓。

## 已有 Python 环境

可在自行维护的隔离环境中安装运行依赖，用 `python -X utf8 scripts/connector.py` 替换平台入口。管理命令会记录实际解释器路径，需保证它在用户登录后仍能访问。

```sh
python -X utf8 -m pip install -r requirements.txt
python -X utf8 scripts/connector.py --help
python -X utf8 scripts/connector.py init --help
```

## 开发与发布检查

在仓库根目录使用独立开发环境。不要让测试依赖进入服务的运行环境。测试使用临时工作区、临时 Git 仓库、模拟厂商响应和随机回环端口，不注册系统自启。

```sh
python -X utf8 -m pip install -r requirements.txt pytest pyright ruff
python -X utf8 -m pytest
python -X utf8 -m pyright
python -X utf8 -m ruff check .
python -X utf8 -m ruff format --check .
python -X utf8 scripts/audit_public.py
python -X utf8 scripts/audit_public.py --history
```

将需要额外排除的组织名、个人名、域名等通过临时环境变量 `GC_AUDIT_TERMS` 传入，多个值用逗号分隔，不要把实际词表提交到仓库。默认检查工作树、未跟踪文件以及被忽略的本机敏感文件。`--history` 检查本地所有引用可达的历史文件版本。命中时返回非零状态，只显示文件、行号和规则名。

工作树通过不代表旧提交、作者元数据、远程引用或外部附件可公开。发布前人工核查授权、历史和制品。历史含内部信息时，可从审核后的提交导出干净快照，另建公开仓库。不要直接发布旧历史。
