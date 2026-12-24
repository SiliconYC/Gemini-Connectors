"""前台运行单个角色，自启管理器和人工启动共用入口。"""

import hashlib
import hmac
import logging
import os
import re
import secrets
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx2
import uvicorn
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from .config import Installation, reveal
from .paths import SetupError, private_dir, public_env
from .providers import tunnel_command

CHALLENGE = "X-Connector-Challenge"
PROOF = "X-Connector-Proof"


def proof(settings: Installation, nonce: str) -> str:
    """公网地址返回正确挑战应答后，体检才会将密钥发往该域名。"""
    key = settings.deployment.path.encode()
    fingerprint = hashlib.sha256(
        settings.model_dump_json(by_alias=True).encode()
    ).digest()
    return hmac.digest(key, nonce.encode() + fingerprint, "sha256").hex()


def protected_app(settings: Installation) -> ASGIApp:
    from src.server import api_应用

    app = api_应用(settings)
    path = settings.deployment.path.encode()

    async def guard(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            if not hmac.compare_digest(scope["path"].encode(), path):
                headers = {"Cache-Control": "no-store"}
                if scope["path"] == "/mcp" and scope["method"] == "GET":
                    nonce = Headers(scope=scope).get(CHALLENGE, "")
                    if re.fullmatch("[a-f0-9]{32}", nonce):
                        headers[PROOF] = proof(settings, nonce)
                await Response(status_code=401, headers=headers)(scope, receive, send)
                return
            scope = dict(scope, path="/mcp", raw_path=b"/mcp")
        await app(scope, receive, send)

    return guard


def identify(client: httpx2.Client, base: str, settings: Installation) -> None:
    nonce = secrets.token_hex(16)
    response = client.get(base + "/mcp", headers={CHALLENGE: nonce})
    if response.status_code != 401:
        raise SetupError(f"/mcp 期望 401，收到 {response.status_code}")
    if not hmac.compare_digest(
        response.headers.get(PROOF, "").encode(), proof(settings, nonce).encode()
    ):
        raise SetupError("401 但未通过实例校验，检查回源、请求头或重启服务。")


@contextmanager
def role_lock(path: Path, create: bool = True) -> Iterator[None]:
    """内核持有文件锁，退出即释放。锁文件本身不是进程存活的证据。"""
    with path.open("a+b" if create else "r+b") as file:
        file.seek(0)
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def running(home: Path, role: str) -> bool:
    try:
        with role_lock(home / "logs" / (role + ".lock"), False):
            return False
    except FileNotFoundError:
        return False
    except OSError as exc:
        if exc.errno in (11, 13, 35) and (home / "logs" / (role + ".lock")).is_file():
            return True
        raise


def tunnel(settings: Installation, home: Path) -> int:
    dep = settings.deployment
    command, extra = tunnel_command(settings)
    with httpx2.Client(trust_env=False, timeout=3, follow_redirects=False) as client:
        for attempt in range(15):
            try:
                identify(client, settings.origin, settings)
                break
            except httpx2.TransportError:
                if attempt == 14:
                    raise SetupError("本机服务未就绪，隧道未启动。") from None
                time.sleep(1)
    # 保留用户终端的授权提示，但不记录厂商输出中的请求路径和凭据。
    with (
        role_lock(home / "logs/client.lock"),
        subprocess.Popen(
            command,
            env=public_env() | extra,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        ) as child,
    ):

        def stop(*_args: object) -> None:
            child.terminate()

        previous = signal.signal(signal.SIGTERM, stop)
        try:
            assert child.stdout is not None
            for raw in child.stdout:
                line = (
                    raw.decode("utf8", "replace")
                    .rstrip()
                    .replace(settings.deployment.path, "[redacted]")
                )
                if dep.credential:
                    line = line.replace(reveal(dep.credential), "[redacted]")
                if sys.stdout and sys.stdout.isatty():
                    print(line)
                elif "Registered tunnel connection" in line:
                    logging.getLogger(__name__).info("隧道已连接")
                elif re.search(r"\b(ERR|ERROR|FATAL)\b", line, re.IGNORECASE):
                    logging.getLogger(__name__).error(
                        "隧道客户端报告错误，请在终端执行 run tunnel 排查。"
                    )
            return child.wait() or 1
        finally:
            signal.signal(signal.SIGTERM, previous)
            if child.poll() is None:
                child.terminate()


def run(settings: Installation, home: Path, role: str) -> int:
    logs = home / "logs"
    private_dir(logs)
    if running(home, role):
        raise SetupError(f"{role} 已经运行。")
    with role_lock(logs / (role + ".lock")):
        logging.basicConfig(
            filename=logs / (role + ".log"),
            encoding="utf8",
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(message)s",
        )
        logging.getLogger(__name__).info("starting %s", role)
        if role == "tunnel":
            return tunnel(settings, home)
        uvicorn.run(
            protected_app(settings),
            host="127.0.0.1",
            port=settings.服务.端口,
            proxy_headers=False,
            access_log=False,
            ws="none",
            log_level="warning",
            log_config=None,
        )
        return 0
