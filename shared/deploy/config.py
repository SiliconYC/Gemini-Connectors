"""向导专用配置，旧版入口的严格模型会拒绝误用此文件。"""

import base64
import ctypes
import json
import os
import re
import sys
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from shared.config.settings import 严格模型_基类, 配置_类

from .arguments import Mode
from .paths import ROOT, SetupError, overlaps, save

TOKEN_VARS = {"cloudflare-token": "CF_TUNNEL_TOKEN", "ngrok": "NGROK_AUTHTOKEN"}


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _dpapi(data: bytes, decrypt: bool) -> bytes:
    """只使用当前 Windows 用户作用域，禁止交互式弹窗。"""
    if sys.platform != "win32":
        raise SetupError("无法在这台机器上解密 Windows 凭据。")
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buffer))
    result = Blob()
    api = ctypes.windll.crypt32
    operation = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not operation(
        ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)
    ):
        raise SetupError("Windows DPAPI 失败，请使用创建配置的用户登录。")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def protect(value: str) -> str:
    if not value or os.name != "nt":
        return value
    return "dpapi:" + base64.b64encode(_dpapi(value.encode(), False)).decode()


def reveal(value: str) -> str:
    if value.startswith("dpapi:"):
        return _dpapi(base64.b64decode(value[6:], validate=True), True).decode()
    if value and os.name == "nt":
        raise SetupError("Windows 凭据必须使用 DPAPI。")
    return value


def domain_name(value: str) -> str:
    domain = value.strip().lower().removesuffix(".")
    labels = domain.split(".")
    if (
        len(domain) > 253
        or len(labels) < 2
        or labels[-1].isdigit()
        or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
            for part in labels
        )
    ):
        raise SetupError("请输入完整域名，不含协议、端口、通配符或路径。")
    return domain


def check_token(mode: str, value: str) -> None:
    if not re.fullmatch(r"[!-~]+", value):
        raise SetupError("凭据为空或含空白字符，请仅提供单条 Token。")
    if mode == "cloudflare-token":
        try:
            data = json.loads(base64.b64decode(value, validate=True))
            if not isinstance(data, dict) or not all(
                data.get(k) for k in ("a", "t", "s")
            ):
                raise ValueError
        except (ValueError, TypeError):
            raise SetupError(
                "需要 Tunnel Token，请勿使用 API Token 或整条安装命令。"
            ) from None


def check_client(client: Path, workspaces: list[Path]) -> None:
    """客户端接收隧道凭据，不能从项目中加载可被文件工具替换的程序。"""
    resolved = client.resolve()
    if any(
        resolved.is_relative_to(path) or client.is_relative_to(path)
        for path in [ROOT, *workspaces]
    ):
        raise SetupError("隧道客户端不能放在代码仓或业务工作区内。")


class Deployment(严格模型_基类):
    format: Literal["easy-toolbox-v1"] = "easy-toolbox-v1"
    mode: Mode
    domain: str = ""
    path_key: str = Field(repr=False)
    credential: str = Field("", repr=False)
    client: str = ""

    @property
    def path(self) -> str:
        return "/mcp-" + reveal(self.path_key)

    def check(self) -> None:
        if not re.fullmatch(r"/mcp-[A-Za-z0-9_-]{43}", self.path):
            raise SetupError("受保护路径无效，请检查配置。")
        if self.domain and domain_name(self.domain) != self.domain:
            raise SetupError("域名格式无效。")
        if self.mode != "manual" and (
            not self.domain or not Path(self.client).is_absolute()
        ):
            raise SetupError("隧道缺少域名或客户端绝对路径。")
        if self.mode == "tailscale-funnel" and not self.domain.endswith(".ts.net"):
            raise SetupError("Funnel 需要本机的 .ts.net 域名。")
        if self.mode in TOKEN_VARS:
            check_token(self.mode, reveal(self.credential))
        elif self.credential:
            raise SetupError("当前模式不应保存隧道凭据。")


class Installation(配置_类):
    deployment: Deployment

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.服务.端口}"

    def check(self, home: Path) -> None:
        self.api_预检(home / "config.json")
        self.deployment.check()
        svc = self.服务
        domain = self.deployment.domain
        if (
            svc.主机 != "127.0.0.1"
            or svc.令牌
            or svc.允许主机 != ([domain] if domain else [])
        ):
            raise SetupError("请检查回环监听、路径认证和 allowed_hosts 设置。")
        if svc.备份 != home / "backups":
            raise SetupError("向导备份目录必须位于独立配置目录下。")
        roots: list[Path] = []
        for item in self.工作区.values():
            if overlaps(item.根, home) or overlaps(item.根, ROOT):
                raise SetupError("代码仓、配置目录和工作区不能相同或互相嵌套。")
            if any(overlaps(item.根, other) for other in roots):
                raise SetupError("请勿重复或嵌套挂载工作区。")
            roots.append(item.根)
        if self.deployment.client:
            check_client(Path(self.deployment.client), roots)

    def write(self, home: Path) -> None:
        self.check(home)
        body = (self.model_dump_json(by_alias=True, indent=2) + "\n").encode()
        path = home / "config.json"
        if not path.exists() or path.read_bytes() != body:
            save(path, body)


def load(home: Path) -> Installation:
    cfg = home / "config.json"
    if not cfg.is_file():
        raise SetupError("没有向导配置，请先运行 init。")
    try:
        settings = Installation.model_validate_json(cfg.read_bytes())
        settings.check(home)
        return settings
    except ValidationError:
        raise SetupError(
            "config.json 字段或类型错误，请检查工作区和隧道配置。"
        ) from None
    except (ValueError, PermissionError):
        raise SetupError("工作区无效，请检查路径、别名、任务及权限设置。") from None
