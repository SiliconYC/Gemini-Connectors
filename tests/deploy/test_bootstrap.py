"""首次、重复运行与环境变量隔离，全程不安装软件。"""

import hashlib
import importlib.util
import os
import secrets
from pathlib import Path

import pytest

from scripts import bootstrap
from shared.deploy.paths import PRIVATE_ENV, ROOT, SetupError


def test_help_before_install(home: Path, capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as exc:
        bootstrap.bootstrap(["init", "--help"])
    assert exc.value.code == 0 and not home.exists()
    assert "cloudflare-token" in capsys.readouterr().out


def test_first_run_repeat_and_secrets(home: Path, monkeypatch: pytest.MonkeyPatch):
    runtime = home / "runtime"
    exe = runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    pip = exe.parent / ("pip.exe" if os.name == "nt" else "pip")
    records = []
    for key in PRIVATE_ENV:
        monkeypatch.setenv(key, secrets.token_urlsafe(24))
    monkeypatch.setenv("PIP_TARGET", str(ROOT))

    def prepare(cmd, *, env, check):
        assert check and not PRIVATE_ENV.intersection(env)
        assert "PIP_TARGET" not in env
        records.append("install" if "pip" in cmd else "venv")
        if "venv" in cmd:
            assert cmd[-1] == str(runtime)
            exe.parent.mkdir(parents=True)
            exe.touch()
            pip.touch()
        else:
            assert cmd[0] == str(exe) and cmd[-1] == str(ROOT / "requirements.txt")
            assert "--require-virtualenv" in cmd

    def cli(cmd, *, env):
        assert cmd[0] == str(exe) and "-I" in cmd
        if cmd[-1] == "init":
            assert PRIVATE_ENV.intersection(env) == {
                "NGROK_AUTHTOKEN",
                "CF_TUNNEL_TOKEN",
            }
        else:
            assert not PRIVATE_ENV.intersection(env)
        records.append(cmd[-1])
        return 0

    monkeypatch.setattr(bootstrap.subprocess, "run", prepare)
    monkeypatch.setattr(bootstrap.subprocess, "call", cli)
    original = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name: True if name == "ensurepip" else original(name),
    )
    with pytest.raises(SetupError):
        bootstrap.bootstrap(["doctor"])
    assert not home.exists()
    assert bootstrap.bootstrap(["init"]) == 0
    assert (runtime / ".dependencies").read_text() == hashlib.sha256(
        (ROOT / "requirements.txt").read_bytes()
    ).hexdigest()
    assert bootstrap.bootstrap(["init"]) == 0
    assert bootstrap.bootstrap(["doctor"]) == 0
    assert records == ["venv", "install", "init", "init", "doctor"]


def test_legacy_dir_never_bootstrapped(home: Path):
    home.mkdir(mode=0o700)
    legacy = home / "config.json"
    legacy.write_text('{"version":1}', encoding="utf8")
    with pytest.raises(SetupError, match="非标准"):
        bootstrap.bootstrap(["init"])
    assert list(home.iterdir()) == [legacy]
