"""私密输入、短时剪贴板和不跟随重定向的团队 API。"""

import getpass
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from shared.version import VERSION

from .config import domain_name
from .paths import SetupError

CODE = re.compile(r"[A-HJ-NP-Z2-9]{4}(?:-[A-HJ-NP-Z2-9]{4}){6}")
DEVICE_ID = re.compile(r"[a-f0-9]{24}")


def private_input(prompt: str, window: bool = False) -> str:
    if not window:
        if not sys.stdin or not sys.stdin.isatty():
            raise SetupError("请使用本机私密输入窗口或交互终端。")
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                return getpass.getpass(prompt + " ").strip()
            except getpass.GetPassWarning:
                raise SetupError("当前终端无法隐藏输入。") from None
    try:
        import tkinter as tk
        from tkinter import simpledialog

    except ImportError:
        raise SetupError("当前 Python 缺少 Tk，请改用本机交互终端。") from None
    try:
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
            result = simpledialog.askstring(
                "Gemini-Connectors", prompt, parent=root, show="*"
            )
        finally:
            root.destroy()
    except (tk.TclError, RuntimeError, OSError):
        raise SetupError("本机无法打开私密窗口，请在交互终端隐藏输入。") from None
    if not result:
        raise SetupError("已取消输入。")
    return result.strip()


@contextmanager
def _clipboard(root, value: str):
    if os.name == "nt":
        from .clipboard_win import Clipboard

        with Clipboard(root.winfo_id()).hold(value):
            yield
        return
    import tkinter as tk

    root.clipboard_clear()
    root.clipboard_append(value)
    try:
        yield
    finally:
        try:
            if root.clipboard_get() == value:
                root.clipboard_clear()
                root.update()
        except tk.TclError:
            pass


def copy_private(value: str, *, invitation: bool = False) -> None:
    """保持进程存活，内容未被替换时才清除。异常退出后请自行清理剪贴板。"""
    try:
        import tkinter as tk
    except ImportError:
        raise SetupError("当前 Python 缺少 Tk，无法复制。") from None
    try:
        root = tk.Tk()
        root.withdraw()
        try:
            with _clipboard(root, value):
                root.update()
                message = (
                    "可私发给同事，口令请另行共享。"
                    if invitation
                    else "请勿粘贴到聊天。"
                )
                print("已复制到本机剪贴板，请在 60 秒内粘贴。" + message, flush=True)
                until = time.monotonic() + 60
                while time.monotonic() < until:
                    root.update()
                    time.sleep(0.25)
        finally:
            root.destroy()
    except (tk.TclError, RuntimeError, OSError):
        raise SetupError("剪贴板不可用，请在本机桌面环境中重试。") from None


def endpoint(server: str) -> str:
    if not server.startswith("https://"):
        raise SetupError("需要公司提供的 HTTPS 服务地址。")
    host = domain_name(server.removeprefix("https://").removesuffix("/"))
    return "https://" + host


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SetupError("团队接口发生重定向，已拒绝转发凭据。")


ERRORS = {
    "denied": "凭据失效或不正确，请核对申请地址和当前口令。",
    "limit": "该来源尝试过多，请稍后再试。",
    "capacity": "团队已达到 30 台设备或每小时 20 次申请的限制。",
    "stale": "团队状态已变化，请重新预览操作。",
    "ownership": "远端资源与登记不一致，请管理员核实，未强行覆盖。",
    "pending": "重置或回收尚未完成，请管理员检查进度。",
    "invalid": "请求格式有误，请核对客户端版本和设备备注。",
    "retry": "服务暂不可用，请保留本机登记并重试。",
}


def post(server: str, action: str, credential: str, **body) -> dict:
    request = Request(
        endpoint(server) + "/v1/" + action,
        headers={
            "User-Agent": "Gemini-Connectors/" + VERSION,
            "Authorization": "Bearer " + credential,
            "Content-Type": "application/json",
        },
        data=json.dumps(body).encode("utf8"),
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=35) as response:
            result = json.loads(response.read(65537))
            if (
                response.status == 200
                and isinstance(result, dict)
                and "error" not in result
            ):
                return result
    except HTTPError as exc:
        reason = ""
        try:
            data = json.loads(exc.read(1024))
            if isinstance(data, dict):
                reason = str(data.get("error"))
        except (OSError, ValueError):
            pass
        finally:
            exc.close()
        detail = ERRORS.get(reason, "请检查团队服务及 Cloudflare 权限后重试。")
        raise SetupError(f"团队接口 HTTP {exc.code}，{detail}") from None
    except (ValueError, OSError):
        pass
    raise SetupError("未取得可靠的团队响应，保留本机登记，重试同一命令。")


def read_code(server: str, *, window: bool, unattended: bool) -> str:
    value = os.environ.pop("GC_TEAM_CODE", "").strip()
    if not value and (window or not unattended):
        value = private_input("核对公司申请服务后输入共享口令\n" + server, window)
    value = value.upper()
    if not CODE.fullmatch(value):
        raise SetupError("需要 7 组、每组 4 位的公司口令。请勿提供隧道或管理员凭据。")
    return value
