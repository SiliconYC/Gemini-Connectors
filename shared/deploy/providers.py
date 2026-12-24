"""隧道客户端发现、校验下载和前台启动命令。"""

import hashlib
import io
import json
import os
import platform
import re
import shlex
import subprocess
import sys
import tarfile
from pathlib import Path
from urllib.request import Request, urlopen

from .config import Installation, reveal
from .paths import ENTRY, SetupError, private_dir, public_env, save

RELEASE = "https://api.github.com/repos/cloudflare/cloudflared/releases/latest"
GITHUB = "https://github.com/cloudflare/cloudflared/releases/download/"
CLIENTS = {
    "cloudflare-token": "cloudflared",
    "tailscale-funnel": "tailscale",
    "ngrok": "ngrok",
}


def asset_name(system: str, machine: str) -> str:
    arch = {
        "amd64": "amd64",
        "x86_64": "amd64",
        "arm64": "arm64",
        "aarch64": "arm64",
    }.get(machine.lower())
    suffix = {"Windows": ".exe", "Darwin": ".tgz", "Linux": ""}.get(system)
    if not arch or suffix is None:
        raise SetupError("没有匹配的便携版，请先手动安装 cloudflared。")
    return f"cloudflared-{system.lower()}-{arch}{suffix}"


def download(url: str, limit: int) -> bytes:
    with urlopen(
        Request(url, headers={"User-Agent": "Gemini-Connectors"}), timeout=60
    ) as response:
        if not response.geturl().startswith("https://"):
            raise SetupError("拒绝非 HTTPS 下载。")
        body = response.read(limit + 1)
    if not body or len(body) > limit:
        raise SetupError("下载文件大小异常。")
    return body


def install_cloudflared(target: Path) -> None:
    name = asset_name(platform.system(), platform.machine())
    print(f"正在获取官方稳定版 {name}…", flush=True)
    release = json.loads(download(RELEASE, 2_000_000))
    asset = next((x for x in release["assets"] if x["name"] == name), None)
    if not asset or release.get("prerelease") or release.get("draft"):
        raise SetupError("当前平台缺少稳定版，请手动安装 cloudflared。")
    url = asset["browser_download_url"]
    if not url.startswith(GITHUB) or not url.endswith("/" + name):
        raise SetupError("发布文件地址异常。")
    digest = asset.get("digest") or ""
    if not digest:
        match = re.search(
            rf"(?m)^{re.escape(name)}:\s*([a-f0-9]{{64}})\s*$",
            release.get("body") or "",
        )
        if match:
            digest = "sha256:" + match.group(1)
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise SetupError("发布页缺少 SHA-256，不安装未校验的程序。")
    data = download(url, 128 * 1024 * 1024)
    if "sha256:" + hashlib.sha256(data).hexdigest() != digest:
        raise SetupError("下载校验失败，未安装。")
    if name.endswith(".tgz"):
        # 只读取单个常规文件，压缩包中的路径不用于写盘。
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            member = next(
                (
                    m
                    for m in archive
                    if m.isfile() and m.name in ("cloudflared", "./cloudflared")
                ),
                None,
            )
            if not member or not 0 < member.size <= 160 * 1024 * 1024:
                raise SetupError("macOS 安装包内容异常。")
            stream = archive.extractfile(member)
            if stream is None:
                raise SetupError("无法读取安装包。")
            data = stream.read()
    private_dir(target.parent)
    save(target, data, 0o700)


def discover(home: Path, mode: str, existing: str = "") -> str:
    if mode == "manual":
        return ""
    name = CLIENTS[mode]
    local = home / "bin" / (name + ".exe" if os.name == "nt" else name)
    # Windows 的可执行文件搜索可能优先命中当前目录或同名批处理文件。
    # 只接受明确安装的客户端，以及 PATH 中绝对目录内的原生入口。
    candidates = [Path(existing), local] if existing else [local]
    candidates.extend(
        folder / local.name
        for folder in (Path(part.strip('"')) for part in os.get_exec_path())
        if folder.is_absolute()
    )
    found = next(
        (
            str(path)
            for path in candidates
            if path.is_absolute() and path.is_file() and os.access(path, os.X_OK)
        ),
        "",
    )
    if not found and mode == "cloudflare-token":
        install_cloudflared(local)
        found = str(local)
    if not found or not os.access(found, os.X_OK):
        raise SetupError(f"请先安装 {name} 并确认命令可用，然后重跑 init。")
    return str(Path(found).absolute())


def tailscale_name(client: str) -> str:
    try:
        result = subprocess.run(
            [client, "status", "--json"],
            capture_output=True,
            check=True,
            timeout=10,
            env=public_env(),
        )
        status = json.loads(result.stdout)
        if status.get("BackendState") == "Running" and status["Self"]["DNSName"]:
            return status["Self"]["DNSName"].rstrip(".").lower()
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError):
        pass
    raise SetupError("请先登录 Tailscale 并启用 MagicDNS，再重跑 init。")


def tunnel_command(settings: Installation) -> tuple[list[str], dict[str, str]]:
    dep = settings.deployment
    if dep.mode == "cloudflare-token":
        return [dep.client, "tunnel", "--no-autoupdate", "run"], {
            "TUNNEL_TOKEN": reveal(dep.credential)
        }
    if dep.mode == "tailscale-funnel":
        return [dep.client, "funnel", settings.origin], {}
    if dep.mode == "ngrok":
        return [
            dep.client,
            "http",
            settings.origin,
            "--url=https://" + dep.domain,
            "--inspect=false",
            "--log=stdout",
        ], {"NGROK_AUTHTOKEN": reveal(dep.credential)}
    raise SetupError("manual 模式的反向代理由你自行管理。")


def ngrok_launcher(home: Path) -> None:
    private_dir(home / "scripts")
    command = [
        sys.executable,
        "-I",
        "-B",
        "-X",
        "utf8",
        str(ENTRY),
        "run",
        "tunnel",
        "--expect-mode",
        "ngrok",
    ]
    if os.name == "nt":

        def quote(value: str) -> str:
            return "'" + value.replace("'", "''") + "'"

        script = (
            "$env:GEMINI_CONNECTORS_HOME="
            + quote(str(home))
            + "\n& "
            + " ".join(map(quote, command))
            + "\nexit $LASTEXITCODE\n"
        )
        save(home / "scripts/start-ngrok.ps1", script.encode("utf-8-sig"))
    else:
        script = (
            "#!/bin/sh\nexport GEMINI_CONNECTORS_HOME="
            + shlex.quote(str(home))
            + "\nexec "
            + shlex.join(command)
            + "\n"
        )
        save(home / "scripts/start-ngrok.sh", script.encode(), 0o700)
