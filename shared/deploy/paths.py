"""安装目录与配置边界。引导器在创建虚拟环境前也使用这些检查。"""

import json
import os
import stat
import tempfile
from pathlib import Path

from shared.path_guard.guard import api_链接

ROOT = Path(__file__).resolve().parents[2]
ENTRY = ROOT / "scripts" / "connector.py"
PRIVATE_ENV = {
    "CF_TUNNEL_TOKEN",
    "TUNNEL_TOKEN",
    "NGROK_AUTHTOKEN",
    "CF_API_TOKEN",
    "CLOUDFLARE_API_TOKEN",
    "GC_TEAM_CODE",
    "GC_DEPLOY_TOKEN",
    "GC_PROVISION_TOKEN",
    "CF_ACCOUNT_ID",
    "CF_ZONE_ID",
    "CF_DOMAIN",
}


def public_env() -> dict[str, str]:
    """只给需要该凭据的子进程显式添加 Token。"""
    return {
        key: value
        for key, value in os.environ.items()
        if key.upper() not in PRIVATE_ENV
    }


class SetupError(Exception):
    """可安全打印给用户的诊断。"""


def overlaps(a: Path, b: Path) -> bool:
    return a.is_relative_to(b) or b.is_relative_to(a)


def home_dir() -> Path:
    if os.getenv("GEMINI_CONNECTORS_CONFIG"):
        raise SetupError(
            "向导只使用 GEMINI_CONNECTORS_HOME，请先取消 GEMINI_CONNECTORS_CONFIG。"
        )
    requested = Path(
        os.getenv("GEMINI_CONNECTORS_HOME") or "~/.gemini-connectors"
    ).expanduser()
    if not requested.is_absolute() or api_链接(requested):
        raise SetupError("配置目录须为绝对路径，不能使用链接。")
    home = requested.resolve()
    if overlaps(home, ROOT) or home == home.parent or home == Path.home().resolve():
        raise SetupError("配置目录须为仓库外的独立子目录。")
    if any((p / ".git").exists() for p in [home, *home.parents]):
        raise SetupError("配置和密钥不能写入 Git 工作区。")
    if (
        home.exists()
        and os.name != "nt"
        and (home.stat().st_uid != os.getuid() or home.stat().st_mode & 0o077)
    ):
        raise SetupError("请将本机配置目录设为当前用户所有、权限 0700。")
    for name in (
        "config.json",
        "team.json",
        "admin",
        "bin",
        "runtime",
        "logs",
        "backups",
        "scripts",
    ):
        if api_链接(home / name):
            raise SetupError("配置目录中的链接不能用于部署。")
    cfg = home / "config.json"
    if cfg.exists():
        try:
            data = json.loads(cfg.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError):
            raise SetupError("config.json 无法读取或 JSON 语法错误，未覆盖。") from None
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("deployment"), dict)
            or data["deployment"].get("format") != "easy-toolbox-v1"
        ):
            raise SetupError(
                "检测到非标准配置，已拒绝覆盖。请设置独立的 GEMINI_CONNECTORS_HOME 和端口。"
            )
        if os.name != "nt" and (
            cfg.stat().st_uid != os.getuid() or stat.S_IMODE(cfg.stat().st_mode) & 0o077
        ):
            raise SetupError("请将 config.json 设为当前用户所有、权限 0600。")
    return home


def private_dir(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if api_链接(path) or not path.is_dir():
        raise SetupError("本机目录不允许链接。")
    if os.name != "nt" and (
        path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077
    ):
        raise SetupError("请将本机配置目录和子目录设为当前用户所有、权限 0700。")


def save(path: Path, body: bytes, mode: int = 0o600) -> None:
    """临时文件与目标同卷。即使覆盖旧配置，也不继承过宽的权限。"""
    if api_链接(path):
        raise SetupError("拒绝写入链接。")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(body)
            stream.close()
            temp.chmod(mode)
            os.replace(temp, path)
        finally:
            stream.close()
            temp.unlink(missing_ok=True)
