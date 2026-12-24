import plistlib
import sys
from pathlib import Path

import pytest

from shared.deploy import autostart
from shared.deploy.paths import ENTRY, SetupError


def test_windows_task(home: Path, monkeypatch: pytest.MonkeyPatch):
    base = home.parent / "interpreter"
    base.mkdir()
    (base / "pythonw.exe").touch()
    monkeypatch.setattr(sys, "base_prefix", str(base))
    monkeypatch.setenv("SystemRoot", str(home.parent))
    calls = []

    def fake(cmd, env):
        calls.append((cmd, env))
        return "Running"

    monkeypatch.setattr(autostart, "run_command", fake)
    assert autostart.windows(home, "tunnel", "install") == "Running"
    cmd, env = calls[0]
    assert env["GC_HOME"] == str(home) and env["GC_ROLE"] == "tunnel"
    assert str(ENTRY) in env["GC_ARGS"] and str(home) in env["GC_ARGS"]
    assert "windows_job.py" in env["GC_ARGS"] and env["GC_EXE"].endswith("pythonw.exe")
    assert str(home) not in cmd[-1]
    assert all(
        s in cmd[-1]
        for s in (
            "AtLogOn",
            "Limited",
            "Interactive",
            "PT10S",
            "-Priority 5",
            "RestartCount 3",
            "IgnoreNew",
            "[TimeSpan]::Zero",
            "-Hidden",
            "Stop-ScheduledTask",
        )
    )
    assert "TUNNEL_TOKEN" not in cmd[-1]
    assert autostart.label(home, "tunnel") != autostart.label(base, "tunnel")


def test_launch_agents(home: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home.parent))
    calls = []

    def fake(args, **kwargs):
        calls.append(args)
        return ""

    monkeypatch.setattr(autostart, "run_command", fake)
    autostart.macos(home, "server", "install")
    path = Path(calls[-1][-1])
    assert calls[-1][:2] == ["launchctl", "bootstrap"]
    assert path.parent == home.parent / "Library/LaunchAgents"
    agent = plistlib.loads(path.read_bytes())
    assert agent["KeepAlive"] and agent["RunAtLoad"]
    assert agent["ProgramArguments"] == autostart.command(home, "server")
    assert agent["ProgramArguments"][0] == sys.executable
    assert Path(agent["StandardErrorPath"]).parent == home / "logs"
    assert agent["StandardOutPath"] == agent["StandardErrorPath"]
    assert agent["Label"] != plistlib.loads(autostart.plist(home, "tunnel"))["Label"]
    monkeypatch.setattr(
        autostart,
        "run_command",
        lambda args, **kw: calls.append(args) or "state = running",
    )
    assert autostart.macos(home, "server", "status") == "Running"
    autostart.macos(home, "server", "uninstall")
    assert calls[-1][1] == "bootout" and not path.exists()


def test_systemd(home: Path, monkeypatch: pytest.MonkeyPatch):
    config = home.parent / "xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    calls = []
    monkeypatch.setattr(
        autostart, "run_command", lambda args, **kwargs: calls.append(args) or "active"
    )
    autostart.linux(home, "tunnel", "install")
    path = next((config / "systemd/user").glob("*.service"))
    assert "--user" in calls[0] and "Restart=on-failure" in path.read_text()
    assert f"WorkingDirectory={home}\n" in path.read_text(encoding="utf8")
    assert autostart.linux(home, "tunnel", "status") == "Running"
    autostart.linux(home, "tunnel", "uninstall")
    assert not path.exists()
    path.write_text("other service", encoding="utf8")
    with pytest.raises(SetupError):
        autostart.linux(home, "tunnel", "install")


def test_roles(home: Path, monkeypatch: pytest.MonkeyPatch):
    calls = []

    def fake(directory, role, action):
        calls.append((role, action))
        assert directory == home
        return "Running"

    for backend in ("windows", "macos", "linux"):
        monkeypatch.setattr(autostart, backend, fake)
    assert list(autostart.manage(home, "cloudflare-token", "install")) == [
        "server",
        "tunnel",
    ]
    assert list(autostart.manage(home, "manual", "status")) == ["server", "tunnel"]
    autostart.manage(home, "manual", "install")
    assert calls[-2:] == [("tunnel", "uninstall"), ("server", "install")]
    autostart.manage(home, "manual", "uninstall")
    assert calls[-2:] == [("tunnel", "uninstall"), ("server", "uninstall")]
