# ◑ 导入
import json
import os
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ..auth.security import api_回环, api_来源主机
from ..path_guard.guard import api_保留名, api_检查根, api_路径

# ◕ 功能
程序根 = Path(__file__).resolve().parents[2]


def api_本机目录() -> Path:
    return (
        Path(os.environ.get("GEMINI_CONNECTORS_HOME", "~/.gemini-connectors"))
        .expanduser()
        .resolve()
    )


def _检查名称(arg_名称: str) -> None:
    if (
        not re.fullmatch(r"[\w-][\w.-]*", arg_名称)
        or arg_名称.endswith(".")
        or api_保留名(arg_名称)
    ):
        raise ValueError("别名或配置名非法")


def api_配置路径(arg_文件: str | None = None, arg_方案: str | None = None) -> Path:
    if arg_方案 is not None:
        _检查名称(arg_方案)
        文件 = api_本机目录() / "profiles" / f"{arg_方案}.json"
    elif arg_文件 is not None:
        文件 = Path(arg_文件)
    elif "GEMINI_CONNECTORS_CONFIG" in os.environ:
        文件 = Path(os.environ["GEMINI_CONNECTORS_CONFIG"])
    else:
        文件 = api_本机目录() / "config.json"
    结果 = 文件.expanduser().resolve()
    if 结果.is_relative_to(程序根):
        raise ValueError("本机配置必须位于程序仓库外")
    return 结果


class 严格模型_基类(BaseModel):
    """拒绝隐式转换，错误信息隐藏原始配置。

    更新日志：
    2026.12.21 - 建立。
    """

    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


class 任务_类(严格模型_基类):
    """固定可执行文件、参数和工作目录。

    更新日志：
    2026.12.21 - 建立。
    """

    命令: str = Field(alias="command", pattern=r"\S")
    参数: list[str] = Field(alias="args")
    目录: str = Field(".", alias="cwd")


class 工作区_类(严格模型_基类):
    """单个工作区的权限与任务。

    更新日志：
    2026.12.21 - 建立。
    """

    根: Path = Field(alias="root")
    可写: bool = Field(False, alias="write")
    可提交: bool = Field(False, alias="git_write")
    可远端: bool = Field(False, alias="git_remote")
    保护分支: list[str] = Field(
        default_factory=lambda: ["main", "master"], alias="protected_branches"
    )
    保护路径: list[str] = Field(default_factory=list, alias="protected_paths")
    任务: dict[str, 任务_类] = Field(default_factory=dict, alias="tasks")

    def api_定位(self, arg_路径: str) -> Path:
        return api_路径(self.根, arg_路径)

    def api_变更(self, arg_路径: str, arg_整树: bool = False) -> Path:
        if not self.可写:
            raise PermissionError("工作区只读，未启用 write")
        return api_路径(
            self.根, arg_路径, tuple(self.保护路径), arg_变更=True, arg_整树=arg_整树
        )


class 服务_类(严格模型_基类):
    """服务监听与资源限制。

    更新日志：
    2026.12.21 - 建立。
    """

    主机: str = Field("127.0.0.1", alias="host", pattern=r"^[a-zA-Z0-9.:-]+$")
    端口: int = Field(8765, alias="port", ge=1, le=65535)
    令牌: str = Field("", alias="auth_token", repr=False, pattern=r"^[!-~]*$")
    允许主机: list[str] = Field(default_factory=list, alias="allowed_hosts")
    来源: list[str] = Field(default_factory=list, alias="allowed_origins")
    备份: Path = Field(
        default_factory=lambda: api_本机目录() / "backups", alias="backup_dir"
    )
    文件兆数: int = Field(2, alias="max_file_size_mb", gt=0)
    读取字节: int = Field(18432, alias="max_read_bytes", gt=0)
    输出字符: int = Field(16000, alias="max_output_chars", gt=0)
    默认秒数: int = Field(60, alias="default_timeout_sec", gt=0)
    最大秒数: int = Field(300, alias="max_timeout_sec", gt=0)


class 配置_类(严格模型_基类):
    """加载并预检版本一配置。

    更新日志：
    2026.12.21 - 建立。
    """

    版本: int = Field(alias="version", ge=1, le=1)
    服务: 服务_类 = Field(
        default_factory=lambda: 服务_类.model_validate({}), alias="server"
    )
    默认: str = Field(alias="default_workspace")
    工作区: dict[str, 工作区_类] = Field(alias="workspaces", min_length=1)

    def api_预检(self, arg_文件: Path, arg_允许外网: bool = False) -> None:
        服务 = self.服务
        if not arg_允许外网 and not api_回环(服务.主机):
            raise ValueError("非回环地址需要 --allow-non-loopback")
        for 主机 in 服务.允许主机:
            # 只允许具体 Host，可携带端口，禁止 SDK 的通配符和 URL 路径。
            if not 主机.isascii():
                raise ValueError("allowed_hosts 请使用 ASCII 域名")
            api_来源主机("https://" + 主机)
        for 来源 in 服务.来源:
            api_来源主机(来源)
        if 服务.默认秒数 > 服务.最大秒数:
            raise ValueError("默认超时超过上限")
        if self.默认 not in self.工作区:
            raise ValueError("default_workspace 未定义")
        if not 服务.备份.expanduser().is_absolute():
            raise ValueError("backup_dir 必须为绝对路径或以 ~ 开头")
        服务.备份 = 服务.备份.expanduser().resolve()
        if 服务.备份.is_relative_to(程序根) or (
            服务.备份.exists() and not 服务.备份.is_dir()
        ):
            raise ValueError("备份必须使用程序仓库外的目录")
        for 别名, 区 in self.工作区.items():
            _检查名称(别名)
            区.根 = api_检查根(区.根, 区.可写 or 区.可提交 or 区.可远端)
            if (
                服务.备份.is_relative_to(区.根)
                or 区.根.is_relative_to(服务.备份)
                or arg_文件.is_relative_to(区.根)
            ):
                raise ValueError("工作区必须与配置文件和备份目录分离")
            区.保护路径 = [
                区.api_定位(项).relative_to(区.根).as_posix() for 项 in 区.保护路径
            ]
            for 名, 任务 in 区.任务.items():
                if (
                    not 名.strip()
                    or not 区.api_定位(任务.目录).is_dir()
                    or any("\0" in 项 for 项 in [任务.命令, *任务.参数])
                ):
                    raise ValueError(f"任务名称、命令或目录无效 {名}")


def api_加载(
    arg_文件: Path,
    arg_主机: str | None = None,
    arg_端口: int | None = None,
    arg_允许外网: bool = False,
) -> 配置_类:
    if not arg_文件.is_file():
        raise ValueError("缺少配置，请运行 python scripts/init_config.py")
    数据 = json.loads(arg_文件.read_text(encoding="utf-8-sig"))
    if not isinstance(数据, dict) or not isinstance(
        数据.setdefault("server", {}), dict
    ):
        raise TypeError("配置及 server 必须为对象")
    if arg_主机 is not None:
        数据["server"]["host"] = arg_主机
    if arg_端口 is not None:
        数据["server"]["port"] = arg_端口
    配置 = 配置_类.model_validate_json(json.dumps(数据))
    配置.api_预检(arg_文件, arg_允许外网)
    return 配置
