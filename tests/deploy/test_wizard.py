import base64
import hashlib
import io
import json
import os
import secrets
import sys
import tarfile
from pathlib import Path

import pytest

from shared.deploy import cli, providers
from shared.deploy.config import Installation, domain_name, load
from shared.deploy.paths import ROOT, SetupError, home_dir

INIT = ["init", "--non-interactive", "--no-autostart"]


def test_interactive(home: Path, monkeypatch: pytest.MonkeyPatch):
    project = home.parent / "my-project"
    inputs = iter(["", str(project), "", "", "", "", "", "4", "", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    assert cli.main(["init", "--no-autostart"]) == 0
    initial = load(home)
    assert not initial.工作区["main"].可写 and not initial.工作区["main"].可提交
    assert not initial.工作区["main"].任务
    assert initial.deployment.mode == "manual" and not initial.deployment.domain
    assert initial.服务.主机 == "127.0.0.1" and initial.服务.端口 == 8765
    assert len(initial.deployment.path) == 48
    inputs = iter(["", "", "", ""])
    assert cli.main(["init", "--no-autostart"]) == 0
    assert load(home).deployment.path == initial.deployment.path


def test_many_workspaces_and_rotation(home: Path, settings: Installation):
    original = home / "config.json"
    content = original.read_bytes()
    assert cli.main(INIT) == 0 and content == original.read_bytes()
    if os.name == "nt":
        assert settings.deployment.path_key.startswith("dpapi:")
        assert settings.deployment.path[5:].encode() not in content
    else:
        assert original.stat().st_mode & 0o777 == 0o600
        assert home.stat().st_mode & 0o777 == 0o700
    docs = home.parent / "other"
    docs.mkdir()
    tasks = home.parent / "tasks.json"
    tasks.write_text(
        json.dumps({"status": {"command": "git", "args": ["status"]}}), encoding="utf8"
    )
    assert (
        cli.main(
            [
                *INIT,
                "--workspace",
                f"docs={docs}",
                "--write",
                "docs",
                "--git-write",
                "docs",
                "--tasks",
                f"docs={tasks}",
            ]
        )
        == 0
    )
    updated = load(home)
    assert updated.deployment.path == settings.deployment.path
    assert updated.默认 == "main" and not updated.工作区["main"].可写
    area = updated.工作区["docs"]
    assert (
        area.可写
        and area.可提交
        and not area.可远端
        and area.任务["status"].命令 == "git"
    )
    assert cli.main([*INIT, "--rotate-path"]) == 0
    assert load(home).deployment.path != settings.deployment.path


def test_no_takeover(home: Path, monkeypatch: pytest.MonkeyPatch):
    home.mkdir()
    old = home / "config.json"
    for content in (b"{", b'{"version":1,"workspaces":{}}'):
        old.write_bytes(content)
        for args in (INIT, ["doctor"], ["autostart", "uninstall"]):
            assert cli.main(args) == 1 and old.read_bytes() == content
        assert list(home.iterdir()) == [old]
    monkeypatch.setenv("GEMINI_CONNECTORS_HOME", str(ROOT / "temporary"))
    with pytest.raises(SetupError):
        home_dir()
    monkeypatch.setenv("GEMINI_CONNECTORS_HOME", str(home.parent / "external"))
    (home.parent / ".git").mkdir()
    with pytest.raises(SetupError):
        home_dir()


def test_reject_invalid_workspace(home: Path, settings: Installation):
    other = home.parent / "other"
    other.mkdir()
    for alias, path in [
        ("same", home),
        ("nested", home / "logs"),
        ("root", ROOT),
        ("parent", home.parent),
        ("main", other),
        ("missing", other / "missing"),
        ("new", settings.工作区["main"].根),
    ]:
        assert cli.main([*INIT, "--workspace", f"{alias}={path}"]) == 1
    assert cli.main([*INIT, "--port", "70000"]) == 1
    assert cli.main([*INIT, "--git-write", "missing"]) == 1
    assert settings == load(home)


@pytest.mark.parametrize(
    "value",
    [
        "https://test.example.com",
        "example.com/a",
        "user@example.com",
        "*.example.com",
        "foo:8080",
        "example..org",
        "127.0.0.1",
        "bad-.example",
        "bad\n.example",
    ],
)
def test_invalid_host(value: str):
    with pytest.raises(SetupError):
        domain_name(value)


@pytest.mark.parametrize("mode", ["cloudflare-token", "ngrok", "tailscale-funnel"])
def test_provider_init(
    mode: str,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    client = sys.executable
    monkeypatch.setattr(providers, "discover", lambda *args: client)
    monkeypatch.setattr(providers, "tailscale_name", lambda _: "my-node.example.ts.net")
    token = secrets.token_urlsafe(32)
    if mode == "cloudflare-token":
        token = base64.b64encode(
            json.dumps({"a": "account", "t": "tunnel", "s": token}).encode()
        ).decode()
        monkeypatch.setenv("CF_TUNNEL_TOKEN", token)
    if mode == "ngrok":
        monkeypatch.setenv("NGROK_AUTHTOKEN", token)
    args = [*INIT, "--workspace", f"main={home.parent / 'my-project'}", "--mode", mode]
    if mode != "tailscale-funnel":
        args += ["--domain", "mcp-alice-win.example.com"]
    assert cli.main(args) == 0
    original = (home / "config.json").read_bytes()
    assert cli.main(args) == 0 and original == (home / "config.json").read_bytes()
    config = load(home)
    assert config.服务.允许主机 == [config.deployment.domain]
    cmd, env = providers.tunnel_command(config)
    assert token not in " ".join(cmd)
    logs = capsys.readouterr()
    assert token not in logs.out + logs.err
    if mode == "ngrok":
        launcher = next((home / "scripts").glob("start-ngrok.*"))
        assert token not in launcher.read_text(encoding="utf-8-sig")
        assert env == {"NGROK_AUTHTOKEN": token}
    elif mode == "cloudflare-token":
        assert env == {"TUNNEL_TOKEN": token}
    else:
        assert not env and config.deployment.domain.endswith(".ts.net")
        assert cmd == [client, "funnel", config.origin]
        assert "tailscale funnel" in logs.out
    assert cli.main([*INIT, "--mode", "manual"]) == 0
    assert not load(home).deployment.credential


def test_missing_or_invalid_token(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(
        providers, "discover", lambda *args: pytest.fail("凭据无效时不应触发下载")
    )
    for value in ("", secrets.token_urlsafe(32)):
        monkeypatch.setenv("CF_TUNNEL_TOKEN", value)
        assert (
            cli.main(
                [
                    *INIT,
                    "--workspace",
                    f"main={home.parent / 'my-project'}",
                    "--mode",
                    "cloudflare-token",
                    "--domain",
                    "mcp-alice-win.example.com",
                ]
            )
            == 1
        )
        assert not (home / "config.json").exists()
        out = capsys.readouterr()
        assert not value or value not in out.out + out.err


def test_no_project_client(home: Path, monkeypatch: pytest.MonkeyPatch):
    root = home.parent / "my-project"
    fake = root / ("tailscale.exe" if os.name == "nt" else "tailscale")
    fake.touch(mode=0o700)
    monkeypatch.setenv("PATH", str(root))
    monkeypatch.setattr(
        providers, "tailscale_name", lambda _: pytest.fail("不应执行工作区内的客户端")
    )
    assert (
        cli.main([*INIT, "--mode", "tailscale-funnel", "--workspace", f"main={root}"])
        == 1
    )
    assert not (home / "config.json").exists()


def test_doctor_rejects_modified_config(
    home: Path, settings: Installation, capsys: pytest.CaptureFixture[str]
):
    path = home / "config.json"
    doc = json.loads(path.read_bytes())
    # POSIX 允许 32 字节明文路径密钥，使用短值才能在两类平台都触发拒绝。
    key = secrets.token_urlsafe(16)
    for section, name, value in [
        ("server", "host", "0.0.0.0"),
        ("server", "allowed_hosts", ["other.example.org"]),
        ("deployment", "path_key", key),
        ("workspaces", "nested", doc["workspaces"]["main"]),
    ]:
        changed = json.loads(json.dumps(doc))
        changed[section][name] = value
        path.write_text(json.dumps(changed), encoding="utf8")
        assert cli.main(["doctor"]) == 1
        out = capsys.readouterr()
        assert "FAIL" in out.err and key not in out.err + out.out
        assert settings.deployment.path not in out.err + out.out


def test_ngrok_launcher_does_not_start_another_provider(
    home: Path, settings: Installation, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(cli, "run", lambda *_: pytest.fail("旧启动器不能运行其他隧道"))
    assert cli.main(["run", "tunnel", "--expect-mode", "ngrok"]) == 1


def test_install_choice(home: Path, monkeypatch: pytest.MonkeyPatch):
    calls = []
    monkeypatch.setattr(cli.autostart, "manage", lambda *args: calls.append(args))
    monkeypatch.setattr(cli, "doctor", lambda *args, **kwargs: 0)
    assert (
        cli.main(
            [
                "init",
                "--non-interactive",
                "--workspace",
                f"main={home.parent / 'my-project'}",
                "--autostart",
            ]
        )
        == 0
    )
    assert calls == [(home, "manual", "install")]


@pytest.mark.parametrize(
    ("platform", "arch", "asset"),
    [
        ("Windows", "AMD64", "cloudflared-windows-amd64.exe"),
        ("Darwin", "arm64", "cloudflared-darwin-arm64.tgz"),
        ("Linux", "x86_64", "cloudflared-linux-amd64"),
    ],
)
def test_download(
    platform: str, arch: str, asset: str, home: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(providers.platform, "system", lambda: platform)
    monkeypatch.setattr(providers.platform, "machine", lambda: arch)
    assert providers.asset_name(platform, arch) == asset
    data = b"test content"
    if asset.endswith(".tgz"):
        buf = io.BytesIO()
        with tarfile.open(mode="w:gz", fileobj=buf) as archive:
            info = tarfile.TarInfo("cloudflared")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        data = buf.getvalue()
    item = {
        "name": asset,
        "browser_download_url": providers.GITHUB + "test/" + asset,
        "digest": "sha256:" + "0" * 64,
    }

    def fetch(url: str, _limit: int) -> bytes:
        if url == providers.RELEASE:
            return json.dumps({"assets": [item]}).encode()
        assert url == item["browser_download_url"]
        return data

    monkeypatch.setattr(providers, "download", fetch)
    dest = home / "bin" / "cloudflared"
    with pytest.raises(SetupError, match="校验"):
        providers.install_cloudflared(dest)
    assert not dest.exists()
    item["digest"] = "sha256:" + hashlib.sha256(data).hexdigest()
    providers.install_cloudflared(dest)
    assert dest.read_bytes() == b"test content"
