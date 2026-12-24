"""团队接入。设备回执单独保存，不改变常驻服务的配置格式。"""

import argparse
import json
import os
import re
import secrets
import sys
from pathlib import Path

from . import autostart, providers, wizard
from .config import Deployment, Installation, domain_name, load, protect, reveal
from .doctor import doctor
from .paths import SetupError, private_dir, save
from .runtime import role_lock
from .team_io import DEVICE_ID, copy_private, endpoint, post, read_code


def receipt(home: Path) -> dict:
    path = home / "team.json"
    if not path.exists():
        return {}
    if os.name != "nt" and (
        path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077
    ):
        raise SetupError("团队登记须由当前用户持有且权限为 0600。")
    try:
        doc = json.loads(path.read_bytes())
        if (
            isinstance(doc, dict)
            and doc["server"] == endpoint(doc["server"])
            and re.fullmatch(r"[\w-]{43}", reveal(doc["device"]), re.ASCII)
            and (not doc.get("id") or DEVICE_ID.fullmatch(doc["id"]))
        ):
            return doc
    except (KeyError, ValueError, TypeError, AttributeError):
        pass
    raise SetupError("本机登记无法读取，不自动覆盖。")


def remember(home: Path, record: dict) -> None:
    save(home / "team.json", json.dumps(record).encode())


def remote(record: dict, action: str) -> dict:
    result = post(record["server"], action, reveal(record["device"]))
    if action == "status":
        if result.get("state") not in ("active", "pending", "revoking", "absent"):
            raise SetupError("无法核对设备状态。")
        if (
            result["state"] != "absent"
            and not record.get("pending")
            and record.get("id")
            and (
                record["id"] != result.get("id") or record["host"] != result.get("host")
            )
        ):
            raise SetupError("设备与远端登记不匹配。")
    return result


def same_install(settings: Installation, record: dict) -> bool:
    dep = settings.deployment
    return (
        dep.mode == "cloudflare-token"
        and dep.domain in (record.get("host"), record.get("installing"))
        and settings.服务.端口 == 8765
    )


def check_result(result: dict) -> None:
    uid = result.get("id")
    host = result.get("host")
    if not (
        result.get("state") == "active"
        and isinstance(uid, str)
        and DEVICE_ID.fullmatch(uid)
        and isinstance(host, str)
        and host.startswith("mcp-" + uid + ".")
        and isinstance(result.get("token"), str)
        and domain_name(host) == host
    ):
        raise SetupError("服务返回的设备地址异常，未启用。")


def verify(home: Path, settings: Installation, copy: bool, install: bool) -> int:
    if install:
        autostart.manage(home, settings.deployment.mode, "install")
    status = doctor(
        home, settings, wait=60 if install else 0, require_auto=install, redact=True
    )
    if not status and copy:
        dep = settings.deployment
        copy_private("https://" + dep.domain + dep.path)
    return status


def join(home: Path, args: argparse.Namespace, record: dict) -> int:
    server = endpoint(args.server or record.get("server", ""))
    if record and record["server"] != server:
        raise SetupError("已登记其他团队，拒绝将凭据发送到新地址。")
    old = load(home) if (home / "config.json").exists() else None
    if (
        old
        and not same_install(old, record)
        and (
            old.deployment.mode != "manual"
            or old.deployment.domain
            or old.服务.端口 != 8765
        )
    ):
        raise SetupError("已有其他公网配置或非标准端口，拒绝覆盖。")
    if args.copy_url and args.autostart is False:
        raise SetupError("请先完成启动和体检，再复制地址。")
    data = (
        old.model_dump(mode="json", by_alias=True)
        if old
        else {
            "version": 1,
            "server": {"backup_dir": str(home / "backups")},
            "workspaces": {},
        }
    )
    if (
        not record
        or (not args.non_interactive and not args.prompt)
        or args.workspace
        or args.write
        or args.git_write
        or args.git_remote
        or args.tasks
        or not old
    ):
        wizard.choose_workspaces(args, home, data["workspaces"])
    data.setdefault("default_workspace", next(iter(data["workspaces"])))
    # 先按本地模式预检所有路径与权限，校验失败不创建任何云端资源。
    fresh = protect(secrets.token_urlsafe(32))
    data["server"]["allowed_hosts"] = []
    data["deployment"] = {"mode": "manual", "path_key": fresh}
    checked = Installation.model_validate_json(json.dumps(data))
    checked.check(home)
    previous = remote(record, "status") if record else {"state": "absent"}
    if previous["state"] == "revoking":
        raise SetupError("设备正在回收，请先完成 team leave。")
    if (
        previous["state"] == "active"
        and old
        and same_install(old, record)
        and not record.get("pending")
    ):
        dep = old.deployment
        if not Path(dep.client).is_file():
            dep.client = providers.discover(home, "cloudflare-token")
        if args.rotate_path:
            dep.path_key = fresh
            print("保留团队登记，重启后请在 Gemini 更新连接地址。")
        else:
            print("沿用本机团队登记和受保护地址。")
    else:
        label = args.label or record.get("label") or sys.platform
        if not re.fullmatch(r"[\w .-]{1,40}", label):
            raise SetupError(
                "设备备注限 1 到 40 个字母、汉字、数字、空格、点、下划线或短横线。"
            )
        client = providers.discover(home, "cloudflare-token")
        wizard.check_client(Path(client), [area.根 for area in checked.工作区.values()])
        code = read_code(server, window=args.prompt, unattended=args.non_interactive)
        if not record or (previous["state"] == "absent" and not record.get("pending")):
            record.update(
                device=protect(secrets.token_urlsafe(32)),
                server=server,
                label=label,
                pending=True,
            )
            remember(home, record)
        result = post(
            server, "join", code, device=reveal(record["device"]), label=label
        )
        check_result(result)
        dep = Deployment(
            mode="cloudflare-token",
            domain=result["host"],
            client=client,
            path_key=fresh,
            credential=protect(result["token"]),
        )
        dep.check()
        remember(home, {**record, "installing": dep.domain})
        record.pop("installing", None)
        record.update(id=result["id"], host=dep.domain, pending=False)
    checked.deployment = dep
    checked.服务.允许主机 = [dep.domain]
    for directory in ("logs", "backups"):
        private_dir(home / directory)
    checked.write(home)
    remember(home, record)
    print("工作区和设备登记已保存。")
    if args.autostart is False:
        print("请手动启动 server 和 tunnel，再执行 team copy-url。")
        return 0
    return verify(home, checked, args.copy_url, True)


def leave(home: Path, record: dict, confirmed: bool) -> int:
    if not confirmed and not wizard.ask("确定注销本设备的团队隧道并卸载本配置的自启？"):
        return 1
    # 即使项目已经搬走也应能下线。这里只校验配置结构与设备归属，
    # 不启动服务或访问任何工作区，之后启动仍须通过完整 load 检查。
    config = home / "config.json"
    settings = (
        Installation.model_validate_json(config.read_bytes())
        if config.exists()
        else None
    )
    if (
        settings
        and not same_install(settings, record)
        and settings.deployment.mode != "manual"
    ):
        raise SetupError("本机配置与登记不匹配，拒绝停止其他服务。")
    if remote(record, "leave").get("removed") is not True:
        raise SetupError("未确认云端注销，保留本机配置以便重试。")
    if (settings and same_install(settings, record)) or (
        settings is None and record.get("id")
    ):
        autostart.manage(home, "cloudflare-token", "uninstall")
    if settings and same_install(settings, record):
        settings.服务.允许主机 = []
        settings.deployment = Deployment(
            mode="manual", path_key=protect(secrets.token_urlsafe(32)), credential=""
        )
        save(
            config, (settings.model_dump_json(by_alias=True, indent=2) + "\n").encode()
        )
    (home / "team.json").unlink()
    print("团队登记已解除，保留工作区和备份。请在 Gemini 移除旧应用。")
    return 0


def manage(args: argparse.Namespace, home: Path) -> int:
    private_dir(home)
    with role_lock(home / "team.lock"):
        record = receipt(home)
        if args.action == "join":
            return join(home, args, record)
        if not record:
            raise SetupError("没有团队登记，未操作单独配置的隧道。")
        if args.action == "leave":
            return leave(home, record, args.yes)
        if args.action == "copy-url":
            settings = load(home)
            if not same_install(settings, record):
                raise SetupError("请先完成 team join。")
            return verify(home, settings, True, False)
        result = remote(record, "status")
        print("团队设备", result.get("id", "-"), result["state"])
        return 0 if result["state"] == "active" else 1
