"""仅使用标准库发现或创建用户级 venv，绝不向启动解释器安装包。"""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared.deploy.arguments import parser
from shared.deploy.paths import (
    ENTRY,
    ROOT,
    SetupError,
    home_dir,
    private_dir,
    public_env,
    save,
)


def bootstrap(args: list[str]) -> int:
    admin = args[:1] == ["admin"]
    if not admin and ("-h" in args or "--help" in args or args == ["--version"]):
        parser().parse_args(args)
        return 0
    home = home_dir()
    runtime = home / "runtime"
    interpreter = runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    requirements = ROOT / "requirements.txt"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest().encode()
    marker = runtime / ".dependencies"
    if not interpreter.exists() or not marker.exists() or marker.read_bytes() != digest:
        if not admin and args[:1] != ["init"] and args[:1] != ["team"]:
            raise SetupError("请先运行 init 或 team join 准备运行环境。")
        private_dir(home)
        env = public_env()
        for name in ("PIP_TARGET", "PIP_PREFIX", "PIP_USER", "PIP_ROOT"):
            env.pop(name, None)
        if (
            not interpreter.exists()
            or not (
                runtime / ("Scripts/pip.exe" if os.name == "nt" else "bin/pip")
            ).exists()
        ):
            if sys.platform == "linux":
                import importlib.util

                if not importlib.util.find_spec("ensurepip"):
                    raise SetupError(
                        "缺少 ensurepip。请安装当前 Python 对应的 venv 包（Ubuntu 为 python3-venv）后重试。"
                    )
            print("正在创建用户级 Python 环境…", flush=True)
            subprocess.run(
                [sys.executable, "-I", "-m", "venv", str(runtime)], check=True, env=env
            )
        print("正在安装运行依赖…", flush=True)
        subprocess.run(
            [
                str(interpreter),
                "-I",
                "-X",
                "utf8",
                "-m",
                "pip",
                "install",
                "--require-virtualenv",
                "--disable-pip-version-check",
                "-q",
                "-r",
                str(requirements),
            ],
            env=env,
            check=True,
        )
        save(marker, digest)
    child_env = public_env()
    entry = ENTRY
    if admin:
        entry = ROOT / "scripts" / "admin" / "team.py"
        args = args[1:]
        if args[:1] == ["deploy"]:
            for key in ("GC_DEPLOY_TOKEN", "GC_PROVISION_TOKEN", "CF_DOMAIN"):
                if key in os.environ and not (
                    key == "GC_PROVISION_TOKEN" and "--keep-runtime" in args
                ):
                    child_env[key] = os.environ[key]
    elif args[:2] == ["team", "join"] and "GC_TEAM_CODE" in os.environ:
        child_env["GC_TEAM_CODE"] = os.environ["GC_TEAM_CODE"]
    elif args and args[0] == "init":
        for key in ("CF_TUNNEL_TOKEN", "NGROK_AUTHTOKEN"):
            if key in os.environ:
                child_env[key] = os.environ[key]
    return subprocess.call(
        [str(interpreter), "-I", "-B", "-X", "utf8", str(entry), *args], env=child_env
    )


if __name__ == "__main__":
    try:
        sys.exit(bootstrap(sys.argv[1:]))
    except SetupError as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, subprocess.CalledProcessError):
        sys.exit("无法准备运行环境。请检查 Python 3.11+、venv、目录权限和 PyPI 网络。")
