"""引导器与运行环境共用的命令行定义。查看帮助无需安装依赖。"""

import argparse
from typing import Literal, get_args

from shared.version import VERSION

Mode = Literal["cloudflare-token", "tailscale-funnel", "ngrok", "manual"]
MODES = get_args(Mode)


def options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--non-interactive", action="store_true", help="缺少必填参数直接失败，不询问"
    )
    parser.add_argument(
        "--workspace",
        metavar="ALIAS=DIR",
        action="append",
        default=[],
        help="可多次添加，默认只读",
    )
    parser.add_argument(
        "--write", metavar="ALIAS", action="append", default=[], help="允许文件写入"
    )
    parser.add_argument(
        "--git-write", metavar="ALIAS", action="append", default=[], help="允许本地提交"
    )
    parser.add_argument(
        "--git-remote",
        metavar="ALIAS",
        action="append",
        default=[],
        help="允许拉取和推送",
    )
    parser.add_argument(
        "--tasks",
        metavar="ALIAS=JSON_FILE",
        action="append",
        default=[],
        help="导入固定任务白名单",
    )
    parser.add_argument("--mode", choices=MODES)
    parser.add_argument("--domain", help="只填域名，不带 https://")
    parser.add_argument("--port", type=int, help="回环端口，默认 8765")
    parser.add_argument(
        "--rotate-path", action="store_true", help="使 Gemini 旧地址失效，需重启"
    )
    parser.add_argument(
        "--autostart",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="安装并启动登录任务，或跳过安装",
    )


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        prog="connector", description="配置和检查 easy-toolbox"
    )
    cli.add_argument("--version", action="version", version=VERSION)
    cli.add_argument("--home", help=argparse.SUPPRESS)
    commands = cli.add_subparsers(dest="command", required=True)
    options(commands.add_parser("init", help="初始化或更新工作区和连接方式"))
    auto = commands.add_parser("autostart", help="管理用户登录自启")
    auto.add_argument("action", choices=["install", "uninstall", "status"])
    check = commands.add_parser("doctor", help="验证 MCP，成功后输出私密 URL")
    check.add_argument(
        "--wait", type=int, default=0, metavar="SECONDS", help="等待网络和客户端就绪"
    )
    serve = commands.add_parser("run", help="前台运行单个进程")
    serve.add_argument("role", choices=["server", "tunnel"])
    serve.add_argument("--expect-mode", help=argparse.SUPPRESS)
    return cli
