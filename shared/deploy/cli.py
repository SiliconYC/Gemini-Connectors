"""统一命令入口。只显示可公开诊断，不打印输入内容、凭据或原始异常。"""

import argparse
import logging
import os
import subprocess
import sys
import tarfile

import httpx2
from pydantic import ValidationError

from . import autostart, wizard
from .arguments import parser
from .config import TOKEN_VARS, load
from .doctor import doctor
from .paths import PRIVATE_ENV, SetupError, home_dir
from .runtime import run


def dispatch(args: argparse.Namespace) -> int:
    if args.home:
        os.environ["GEMINI_CONNECTORS_HOME"] = args.home
    home = home_dir()
    if args.command == "team":
        from .team import manage

        return manage(args, home)
    if args.command == "init":
        if (home / "team.json").exists():
            raise SetupError("团队配置请用 team join 编辑工作区，退出请用 team leave。")
        settings, install = wizard.initialize(args, home)
        if not install:
            print(
                "已跳过自启安装，已有任务保持原状。请运行 run server，使用托管隧道时另开终端运行 run tunnel，再执行 doctor。"
            )
            return 0
        print("安装登录任务并等待服务就绪…", flush=True)
        autostart.manage(home, settings.deployment.mode, "install")
        return doctor(home, settings, wait=45, require_auto=True)
    if args.command == "autostart" and args.action == "uninstall":
        autostart.manage(home, "manual", "uninstall")
        print("已停止并移除本配置的登录任务。工作区、凭据和备份已保留。")
        return 0
    settings = load(home)
    if args.command == "doctor":
        return doctor(home, settings, args.wait, redact=args.redact)
    if args.command == "autostart":
        states = autostart.manage(home, settings.deployment.mode, args.action)
        for role, state in states.items():
            print(autostart.label(home, role), state or "已提交启动请求")
        return 0
    if args.expect_mode and args.expect_mode != settings.deployment.mode:
        raise SetupError("隧道模式已更改，请改用当前设置的启动命令。")
    return run(settings, home, args.role)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    for name in PRIVATE_ENV:
        if name == "GC_TEAM_CODE" and args.command == "team" and args.action == "join":
            continue
        if args.command != "init" or name not in TOKEN_VARS.values():
            os.environ.pop(name, None)
    try:
        return dispatch(args)
    except (EOFError, KeyboardInterrupt):
        return 130
    except SetupError as exc:
        error = str(exc)
    except ValidationError as exc:
        error = "配置字段错误：" + ", ".join(
            ".".join(str(k) for k in item["loc"])
            for item in exc.errors(include_input=False)
        )
    except (
        OSError,
        ValueError,
        TypeError,
        RuntimeError,
        KeyError,
        subprocess.SubprocessError,
        httpx2.HTTPError,
        tarfile.TarError,
    ) as exc:
        error = f"{type(exc).__name__}，请检查目录、工作区、网络和隧道客户端。"
    finally:
        os.environ.pop("GC_TEAM_CODE", None)
    if sys.stderr:
        print(
            ("FAIL | 配置 | " if args.command == "doctor" else "错误：") + error,
            file=sys.stderr,
        )
    else:
        logging.getLogger(__name__).error("%s", error)
    return 1
