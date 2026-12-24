"""交互和批处理共用校验、合并及写入流程。"""

import argparse
import getpass
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any

from . import providers
from .arguments import MODES
from .config import (
    TOKEN_VARS,
    Deployment,
    Installation,
    check_client,
    check_token,
    domain_name,
    load,
    protect,
    reveal,
)
from .paths import ROOT, SetupError, overlaps, private_dir


def ask(question: str, default: bool = False) -> bool:
    while True:
        answer = input(question + (" [Y/n] " if default else " [y/N] ")).strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes", "是", "n", "no", "否"):
            return answer in ("y", "yes", "是")
        print("请输入 y 或 n。")


def directory(text: str, home: Path) -> Path:
    value = text.strip().strip("'\"").replace("\\ ", " ")
    if not value:
        raise SetupError("请输入已有项目目录。")
    path = Path(value).expanduser().resolve()
    if not path.is_dir():
        raise SetupError("工作区目录不存在。")
    if overlaps(home, path) or overlaps(ROOT, path):
        raise SetupError("工作区不能与代码仓或配置目录重叠。")
    return path


def register(workspaces: dict[str, Any], alias: str, path: Path) -> dict[str, Any]:
    if not alias or "=" in alias:
        raise SetupError("工作区别名无效。")
    if alias in workspaces and Path(workspaces[alias]["root"]) != path:
        raise SetupError("已有别名指向其他目录，请换一个别名，避免误授旧权限。")
    for name, item in workspaces.items():
        if name != alias and overlaps(Path(item["root"]), path):
            raise SetupError("请勿重复或嵌套挂载工作区。")
    return workspaces.setdefault(alias, {"root": str(path)})


def task_file(value: str) -> dict[str, Any]:
    tasks = json.loads(
        Path(value.strip().strip("'\"")).expanduser().read_text(encoding="utf-8-sig")
    )
    if not isinstance(tasks, dict):
        raise SetupError("任务文件应为任务名到固定命令的 JSON 对象。")
    return tasks


def choose_workspaces(
    args: argparse.Namespace, home: Path, workspaces: dict[str, Any]
) -> None:
    for pair in args.workspace:
        alias, _, path = pair.partition("=")
        register(workspaces, alias, directory(path, home))
    if not args.non_interactive and not args.workspace:
        while not workspaces or ask("添加或编辑工作区？"):
            alias = input("工作区别名 [main] ").strip() or "main"
            old = workspaces.get(alias, {}).get("root", "")
            value = input(f"项目目录 [{old}] ").strip() or old
            try:
                item = register(workspaces, alias, directory(value, home))
            except SetupError as exc:
                print(exc)
                continue
            item["write"] = ask("允许编辑、移动和删除文件？", item.get("write", False))
            item["git_write"] = ask("允许 Git 本地提交？", item.get("git_write", False))
            item["git_remote"] = ask(
                "允许 Git 拉取和推送？", item.get("git_remote", False)
            )
            if ask("导入固定任务白名单？任务以你的系统权限运行"):
                item["tasks"] = task_file(input("任务 JSON 文件路径 "))
    if not workspaces:
        raise SetupError("至少提供一个 --workspace 别名=目录。")
    for flag in ("write", "git_write", "git_remote"):
        for alias in getattr(args, flag):
            if alias not in workspaces:
                raise SetupError("权限参数引用了未知工作区。")
            workspaces[alias][flag] = True
    for pair in args.tasks:
        alias, sep, path = pair.partition("=")
        if not sep or alias not in workspaces:
            raise SetupError("--tasks 格式为 已有别名=JSON文件。")
        workspaces[alias]["tasks"] = task_file(path)


def choose_mode(args: argparse.Namespace, old: Deployment | None) -> str:
    if args.mode:
        return args.mode
    if args.non_interactive:
        return old.mode if old else "manual"
    default = MODES.index(old.mode) + 1 if old else 1
    print("1 Cloudflare（团队）  2 Tailscale Funnel  3 ngrok  4 自有反代或仅本机")
    while True:
        value = input(f"连接方式 [{default}] ").strip() or str(default)
        if value in ("1", "2", "3", "4"):
            return MODES[int(value) - 1]
        print("请选择 1 到 4。")


def choose_deployment(
    args: argparse.Namespace, home: Path, old: Deployment | None, roots: list[Path]
) -> Deployment:
    mode = choose_mode(args, old)
    previous = old if old and old.mode == mode else None

    def find_client() -> str:
        path = providers.discover(home, mode, previous.client if previous else "")
        if path:
            check_client(Path(path), roots)
        return path

    client = ""
    domain = args.domain
    if mode == "tailscale-funnel":
        client = find_client()
        detected = providers.tailscale_name(client)
        if domain and domain_name(domain) != detected:
            raise SetupError("指定域名与本机的 Tailscale DNSName 不符。")
        domain = detected
    elif domain is None:
        domain = previous.domain if previous else ""
        if not args.non_interactive:
            note = "（留空仅本机，输入 - 清除）" if mode == "manual" else ""
            domain = input(f"公网域名{note} [{domain}] ").strip() or domain
            if mode == "manual" and domain == "-":
                domain = ""
    if domain or mode != "manual":
        domain = domain_name(domain)
    credential = ""
    if mode in TOKEN_VARS:
        variable = TOKEN_VARS[mode]
        token = os.environ.get(variable, "").strip()
        if (
            previous
            and domain == previous.domain
            and (
                (
                    token
                    and secrets.compare_digest(
                        token.encode(), reveal(previous.credential).encode()
                    )
                )
                or (
                    not token
                    and (args.non_interactive or ask("沿用现有隧道凭据？", True))
                )
            )
        ):
            credential = previous.credential
        if not credential:
            if not token and not args.non_interactive:
                if not sys.stdin.isatty():
                    raise SetupError(
                        f"请使用交互终端，或通过临时环境变量 {variable} 提供凭据。"
                    )
                token = getpass.getpass(
                    "Tunnel Token（输入不显示） "
                    if mode == "cloudflare-token"
                    else "ngrok Authtoken（输入不显示） "
                ).strip()
            if not token:
                raise SetupError(f"请通过临时环境变量 {variable} 提供凭据。")
            check_token(mode, token)
            credential = protect(token)
        client = find_client()
    reuse = old is not None and not args.rotate_path
    if reuse and not args.non_interactive:
        reuse = ask("沿用当前受保护路径？更换后需更新 Gemini", True)
    path_key = old.path_key if reuse and old else protect(secrets.token_urlsafe(32))
    return Deployment.model_validate(
        {
            "mode": mode,
            "domain": domain,
            "client": client,
            "credential": credential,
            "path_key": path_key,
        }
    )


def initialize(args: argparse.Namespace, home: Path) -> tuple[Installation, bool]:
    old = load(home) if (home / "config.json").exists() else None
    data: dict[str, Any] = (
        old.model_dump(mode="json", by_alias=True)
        if old
        else {
            "version": 1,
            "workspaces": {},
            "server": {"backup_dir": str(home / "backups")},
        }
    )
    choose_workspaces(args, home, data["workspaces"])
    data.setdefault("default_workspace", next(iter(data["workspaces"])))
    if args.port is not None:
        data["server"]["port"] = args.port
    private_dir(home)
    roots = [Path(item["root"]) for item in data["workspaces"].values()]
    dep = choose_deployment(args, home, old.deployment if old else None, roots)
    data["deployment"] = dep.model_dump()
    data["server"]["allowed_hosts"] = [dep.domain] if dep.domain else []
    settings = Installation.model_validate_json(json.dumps(data))
    settings.check(home)
    for sub in ("logs", "backups"):
        private_dir(home / sub)
    if dep.mode == "ngrok":
        providers.ngrok_launcher(home)
    settings.write(home)
    print(
        f"已验证 {len(settings.工作区)} 个工作区，监听 {settings.origin}，模式 {dep.mode}。"
    )
    if dep.mode == "tailscale-funnel":
        print(
            f"Funnel 映射命令：tailscale funnel {settings.origin}（首次使用请先完成 Tailscale 授权）"
        )
    auto = args.autostart
    if auto is None:
        auto = not args.non_interactive and ask("现在安装登录自启并启动？", True)
    return settings, auto
