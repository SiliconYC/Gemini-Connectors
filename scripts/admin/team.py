"""团队管理员在仓库根目录执行。保留本机日志隐私，控制台不输出凭据。"""

import argparse
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.admin import team_deploy, team_store
from shared.deploy import team as employee
from shared.deploy.config import load, protect, reveal
from shared.deploy.paths import SetupError, home_dir, private_dir, save
from shared.deploy.runtime import role_lock
from shared.deploy.team_io import DEVICE_ID, copy_private, post

GUIDE = (
    "https://github.com/SiliconYC/Gemini-Connectors/blob/main/docs/guides/team-agent.md"
)


class Manager:
    def __init__(self, directory: Path, state: dict):
        self.directory = directory
        self.state = state

    def request(self, action: str, **payload) -> dict:
        return post(
            self.state["server"], "admin/" + action, self.state["admin"], **payload
        )

    def status(self, *, doctor: bool = False) -> dict:
        info = self.request("doctor" if doctor else "status")
        if (
            not isinstance(info.get("devices"), list)
            or type(info.get("version")) is not int
            or type(info.get("locked")) is not bool
            or "codeHash" not in info
        ):
            raise SetupError("无法核对管理员状态。")
        return info

    def reconcile(self, info: dict) -> None:
        # 远端已提交但客户端未收到确认时，凭摘要找回同一条口令。
        value = self.state.get("candidate")
        if value and team_store.fingerprint(value) == info["codeHash"]:
            self.state["code"] = self.state.pop("candidate")
            team_store.write(self.directory, self.state)

    def code(self) -> str:
        info = self.status()
        self.reconcile(info)
        current = self.state.get("code")
        if (
            info["locked"]
            or not current
            or team_store.fingerprint(current) != info["codeHash"]
        ):
            raise SetupError("当前口令不可用。请先恢复重置或在管理机轮换口令。")
        return current

    def rotate(self, info: dict, *, reset: bool = False) -> None:
        if info["locked"]:
            raise SetupError("全局重置未完成，请继续 reset-all。")
        candidate = team_store.generate()
        self.state["candidate"] = candidate
        team_store.write(self.directory, self.state)
        expected = team_store.fingerprint(candidate)
        self.request(
            "reset" if reset else "rotate", version=info["version"], codeHash=expected
        )
        new = self.status()
        self.reconcile(new)
        if expected != new["codeHash"] or new["locked"] != reset:
            raise SetupError("未能确认轮换结果，请执行 doctor。")

    def revoke(self, uid: str) -> None:
        if not DEVICE_ID.fullmatch(uid):
            raise SetupError("请输入完整设备编号。")
        if self.request("revoke", id=uid).get("removed") is not True:
            raise SetupError("未确认撤销，请检查登记列表。")

    def adopt(self) -> None:
        """仅登记这台机器正在使用的独立隧道，原配置和远程路由保持原样。"""
        home = self.directory.parent
        with role_lock(home / "team.lock"):
            current = load(home)
            dep = current.deployment
            match = re.fullmatch(
                r"mcp-([a-z0-9][a-z0-9-]{0,58})\." + re.escape(self.state["domain"]),
                dep.domain,
            )
            if not match or dep.mode != "cloudflare-token" or current.服务.端口 != 8765:
                raise SetupError("仅支持当前区域的专用命名隧道和标准端口。")
            record = employee.receipt(home)
            if record:
                if (
                    record["server"] != self.state["server"]
                    or not employee.same_install(current, record)
                    or record.get("pending")
                    or employee.remote(record, "status")["state"] != "active"
                ):
                    raise SetupError("已有其他或过期登记，请先核实 team status。")
                if self.state.get("adoption", {}).get("device") == record["device"]:
                    self.state.pop("adoption")
                    team_store.write(self.directory, self.state)
                print("本机已在团队清单内。")
                return
            # 先落盘恢复材料，避免远端成功而本机断电时失去唯一的设备凭据。
            if "adoption" not in self.state:
                self.state["adoption"] = {
                    "device": protect(secrets.token_urlsafe(32)),
                    "host": dep.domain,
                }
                team_store.write(self.directory, self.state)
            pending = self.state["adoption"]
            if pending["host"] != dep.domain:
                raise SetupError("本机域名与未完成的登记不一致。")
            result = self.request(
                "adopt",
                device=reveal(pending["device"]),
                suffix=match.group(1),
                proof=team_store.fingerprint(reveal(dep.credential)),
            )
            if (
                result.get("host") != dep.domain
                or result.get("state") != "active"
                or not DEVICE_ID.fullmatch(result.get("id", ""))
            ):
                raise SetupError("未能核对本机隧道的登记结果。")
            record = dict(
                pending,
                server=self.state["server"],
                id=result["id"],
                label="admin-local",
                pending=False,
            )
            if employee.remote(record, "status")["state"] != "active":
                raise SetupError("登记尚未生效，请重试。")
            employee.remember(home, record)
            self.state.pop("adoption")
            team_store.write(self.directory, self.state)
            print("原隧道已纳入团队重置范围。现有 Gemini 地址保持不变。")

    def reset(self, info: dict) -> None:
        if not info["locked"]:
            self.rotate(info, reset=True)
            info = self.status()
        self.reconcile(info)
        if not info["locked"]:
            raise SetupError("发号未暂停，停止重置。")
        for d in info["devices"]:
            try:
                self.revoke(d["id"])
                print("已回收", d["id"])
            except SetupError as error:
                print("待重试", d["id"], str(error), file=sys.stderr)
        final = self.status()
        if final["devices"]:
            raise SetupError("仍有未清理的设备，签发保持暂停。排障后重跑 reset-all。")
        self.request("finish", version=final["version"])
        after = self.status()
        if after["locked"] or after["codeHash"] != info["codeHash"]:
            raise SetupError("请检查最终发号状态。")
        print("团队重置完成，旧设备已回收。请重新分发口令。")

    def initialize(self) -> None:
        info: dict = {}
        for delay in (0, 2, 5, 10, 15):
            time.sleep(delay)
            try:
                info = self.status(doctor=True)
                break
            except SetupError:
                if delay == 15:
                    raise
        self.reconcile(info)
        if not info["codeHash"]:
            self.rotate(info)
        self.code()
        print("发号服务已部署，通过连通性及口令核对。执行 invite copy 获取员工说明。")


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__)
    tasks = cli.add_subparsers(dest="command", required=True)
    deploy = tasks.add_parser("deploy", help="首次部署或更新本机记录的 Worker")
    deploy.add_argument("--domain", help="主域名，默认使用已有配置或 CF_DOMAIN")
    deploy.add_argument("--prompt", action="store_true", help="在本机窗口输入凭据")
    deploy.add_argument(
        "--keep-runtime", action="store_true", help="更新程序并保留已有发号凭据"
    )
    tasks.add_parser("adopt-local", help="将本机专用隧道纳入团队管理和重置范围")
    tasks.add_parser("doctor", help="核实后台和口令状态")
    tasks.add_parser("devices", help="查看已登记的设备")
    tasks.add_parser("reset-all", help="暂停签发，回收本部署内的全部设备并轮换口令")
    tasks.add_parser("code").add_argument("action", choices=["copy", "rotate"])
    tasks.add_parser("invite").add_argument("action", choices=["copy", "save"])
    revoke = tasks.add_parser("device", help="撤销单台设备")
    revoke.add_argument("action", choices=["revoke"])
    revoke.add_argument("id")
    return cli


def confirm(text: str) -> None:
    if (
        not sys.stdin.isatty()
        or input(f"输入 {text} 确认，其他输入取消：").strip() != text
    ):
        raise SetupError("已取消，没有提交撤销操作。")


def dispatch(args: argparse.Namespace, folder: Path) -> None:
    state = team_store.read(folder)
    if args.command == "deploy":
        state = team_deploy.deploy(
            folder,
            state,
            args.domain or os.getenv("CF_DOMAIN", ""),
            args.prompt,
            keep_runtime=args.keep_runtime,
        )
        Manager(folder, state).initialize()
        return
    if not state:
        raise SetupError("没有本机管理员配置，请先执行 deploy。")
    manager = Manager(folder, state)
    info = manager.status(doctor=args.command == "doctor")
    manager.reconcile(info)
    if args.command == "code":
        if args.action == "rotate":
            manager.rotate(info)
            print("旧口令已失效，已安装的设备保持不变。")
        copy_private(manager.code())
    elif args.command == "invite":
        manager.code()
        text = (
            f"请阅读 {GUIDE} 并按团队自助模式在本机部署 Gemini-Connectors。\n\n"
            f"公司申请服务为 {state['server']} 。请先核对我授权的工作目录，默认只读。"
            "打开本机私密输入框让我填写共享口令，安装登录自启并执行脱敏体检。"
            "验证通过后把连接地址复制到本机剪贴板，指导我在 Gemini 完成连接。"
            "口令、Token、完整连接地址和工作区内容都不要发到对话中。\n"
        )
        if args.action == "save":
            save(folder / "team-invite.md", text.encode("utf8"))
            print(
                "已保存 admin/team-invite.md，可私发给同事。口令请通过密码管理器另行共享。"
            )
        else:
            copy_private(text, invitation=True)
    elif args.command == "adopt-local":
        manager.adopt()
    elif args.command == "device":
        if not any(d["id"] == args.id for d in info["devices"]):
            raise SetupError("该设备不在本部署清单内。")
        confirm(args.id)
        manager.revoke(args.id)
        if any(d["id"] == args.id for d in manager.status()["devices"]):
            raise SetupError("登记仍存在，请检查撤销状态。")
        print("已撤销该设备。")
    elif args.command == "doctor":
        if info["locked"]:
            raise SetupError("重置仍在进行，请重新执行 reset-all。")
        if not info["codeHash"]:
            raise SetupError("尚未初始化，请执行 code rotate。")
        manager.code()
        print("OK  团队服务、隧道及 DNS 读取、管理员验证、口令摘要一致。")
    else:
        print(
            "已登记",
            len(info["devices"]),
            "/ 30 台。",
            "暂停签发" if info["locked"] else "允许申请",
        )
        for d in info["devices"]:
            print(d["id"], json.dumps(d["label"], ensure_ascii=False), d["state"])
        if args.command == "reset-all":
            print("将撤销以上全部设备和旧共享口令。单独配置的隧道不受影响。")
            confirm("RESET " + str(len(info["devices"])))
            manager.reset(info)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        home = home_dir()
        private_dir(home)
        folder = home / "admin"
        private_dir(folder)
        with role_lock(folder / "team.lock"):
            dispatch(args, folder)
        return 0
    except SetupError as error:
        print(str(error), file=sys.stderr)
    except (EOFError, KeyboardInterrupt):
        return 130
    except (OSError, TypeError, ValueError, KeyError, AttributeError, RuntimeError):
        print("管理员操作未确认，请检查本机配置并核对远端状态。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
