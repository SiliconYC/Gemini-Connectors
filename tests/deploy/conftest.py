import os
import socket
from pathlib import Path

import pytest

from shared.deploy import autostart, cli
from shared.deploy.config import Installation, load


@pytest.fixture(autouse=True)
def isolated_network(monkeypatch: pytest.MonkeyPatch):
    """测试只允许回环服务。漏掉模拟时在 DNS 解析前终止。"""
    resolve = socket.getaddrinfo

    def local(host, *args, **kwargs):
        if host not in (
            "127.0.0.1",
            "localhost",
            "::1",
            b"127.0.0.1",
            b"localhost",
            b"::1",
            None,
        ):
            pytest.fail("部署测试禁止访问外部网络，请模拟厂商响应。")
        return resolve(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", local)
    monkeypatch.setattr(
        autostart,
        "run_command",
        lambda *a, **kw: pytest.fail("测试必须模拟系统自启命令。"),
    )


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "test home"
    (tmp_path / "my-project").mkdir()
    monkeypatch.setenv("GEMINI_CONNECTORS_HOME", str(directory))
    for key in (
        "GEMINI_CONNECTORS_CONFIG",
        "CF_TUNNEL_TOKEN",
        "TUNNEL_TOKEN",
        "NGROK_AUTHTOKEN",
        "CF_API_TOKEN",
        "CLOUDFLARE_API_TOKEN",
        "GC_TEAM_CODE",
        "GC_DEPLOY_TOKEN",
        "GC_PROVISION_TOKEN",
    ):
        monkeypatch.delenv(key, raising=False)
    return directory


@pytest.fixture
def settings(home: Path) -> Installation:
    assert os.environ["GEMINI_CONNECTORS_HOME"] == str(home)
    assert (
        cli.main(
            [
                "init",
                "--non-interactive",
                "--workspace",
                f"main={home.parent / 'my-project'}",
                "--mode",
                "manual",
                "--domain",
                "mcp-alice-win.example.com",
            ]
        )
        == 0
    )
    return load(home)
