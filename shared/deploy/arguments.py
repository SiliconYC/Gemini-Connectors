"""引导器与运行环境共用的命令行定义。查看帮助无需安装依赖。"""

import argparse
from typing import Literal, get_args

from shared.version import VERSION

Mode = Literal["cloudflare-token", "tailscale-funnel", "ngrok", "manual"]
MODES = get_args(Mode)


def options(parser: argparse.ArgumentParser, *, team: bool = False) -> None:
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
    if not team:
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
    team = commands.add_parser("team", help="使用团队共享口令自助接入")
    actions = team.add_subparsers(dest="action", required=True)
    join = actions.add_parser("join", help="申请设备，默认安装自启")
    options(join, team=True)
    join.add_argument("--server", help="公司提供的 HTTPS 发号服务地址")
    join.add_argument("--label", help="可选设备备注，不含私人信息")
    join.add_argument("--prompt", action="store_true", help="在本机独立窗口输入口令")
    join.add_argument(
        "--copy-url", action="store_true", help="成功后临时复制 Gemini 地址"
    )
    actions.add_parser("status", help="仅检查本机登记状态")
    actions.add_parser("copy-url", help="体检通过后临时复制 Gemini 地址")
    leave = actions.add_parser("leave", help="撤销本机设备并卸载自启")
    leave.add_argument("--yes", action="store_true", help="已确认释放本设备")
    auto = commands.add_parser("autostart", help="管理用户登录自启")
    auto.add_argument("action", choices=["install", "uninstall", "status"])
    check = commands.add_parser("doctor", help="验证 MCP，成功后输出私密 URL")
    check.add_argument(
        "--redact", action="store_true", help="不打印地址和工作区详情，适合 Agent"
    )
    check.add_argument(
        "--wait", type=int, default=0, metavar="SECONDS", help="等待网络和客户端就绪"
    )
    serve = commands.add_parser("run", help="前台运行单个进程")
    serve.add_argument("role", choices=["server", "tunnel"])
    serve.add_argument("--expect-mode", help=argparse.SUPPRESS)
    return cli
