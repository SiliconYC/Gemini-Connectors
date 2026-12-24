"""仅管理机使用。Windows 用 DPAPI，macOS 用登录钥匙串，其他平台只允许本人读写。"""

import ctypes
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

from shared.deploy.config import protect, reveal
from shared.deploy.paths import SetupError, private_dir, save
from shared.deploy.team_io import endpoint

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate() -> str:
    return "-".join(
        "".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(7)
    )


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _keychain(directory: Path, value: bytes | None) -> bytes:
    # 密钥仅在内存中传递，不使用 security -w 命令行参数。
    security = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
    core = ctypes.CDLL(
        "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
    )
    service = b"Gemini-Connectors Team"
    user = fingerprint(str(directory)).encode()
    args = (None, len(service), service, len(user), user)
    length = ctypes.c_uint32()
    data = ctypes.c_void_p()
    item = ctypes.c_void_p()
    status = security.SecKeychainFindGenericPassword(
        *args, ctypes.byref(length), ctypes.byref(data), ctypes.byref(item)
    )
    try:
        if status == 0:
            if value is None:
                return ctypes.string_at(data, length.value)
            status = security.SecKeychainItemModifyAttributesAndData(
                item, None, len(value), value
            )
        elif status == -25300:
            if value is None:
                return b"{}"
            status = security.SecKeychainAddGenericPassword(
                *args, len(value), value, None
            )
        if status != 0:
            raise SetupError("无法读写登录钥匙串，请核对当前用户和授权。")
        return b""
    finally:
        if data.value:
            security.SecKeychainItemFreeContent(None, data)
        if item.value:
            core.CFRelease(item)


def read(directory: Path) -> dict:
    private_dir(directory)
    path = directory / "credentials.dat"
    if sys.platform == "darwin":
        data = _keychain(directory, None).decode()
    elif not path.exists():
        return {}
    else:
        if path.is_symlink() or (
            os.name != "nt"
            and (path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077)
        ):
            raise SetupError("管理员凭据文件权限有误。")
        data = reveal(path.read_text(encoding="utf8"))
    obj = json.loads(data)
    if not isinstance(obj, dict):
        raise SetupError("本机管理员配置损坏。")
    if obj and (
        endpoint(obj["server"])
        != "https://" + obj["script"] + "." + obj["subdomain"] + ".workers.dev"
    ):
        raise SetupError("管理员服务地址异常。")
    return obj


def write(directory: Path, state: dict) -> None:
    private_dir(directory)
    data = json.dumps(state)
    if sys.platform == "darwin":
        _keychain(directory, data.encode())
    else:
        save(directory / "credentials.dat", protect(data).encode())
