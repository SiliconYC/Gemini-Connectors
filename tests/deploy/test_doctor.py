import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx2
import pytest
from src.registry import 注册表_类

from shared.deploy import cli, doctor, runtime
from shared.deploy.config import Installation
from shared.deploy.paths import ENTRY


def test_real_service(home: Path, settings: Installation):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        settings.服务.端口 = sock.getsockname()[1]
    settings.write(home)
    command = [sys.executable, "-B", "-X", "utf8", str(ENTRY), "run", "server"]
    # Windows venv 的 python.exe 是转发启动器。与登录任务共用作业对象，
    # 确保测试停止启动器时真正持有监听端口的子进程也退出。
    if sys.platform == "win32":
        command = [
            str(Path(sys.base_prefix) / "python.exe"),
            "-I",
            "-B",
            str(ENTRY.with_name("windows_job.py")),
            *command,
        ]
    with subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=os.environ.copy(),
    ) as process:
        try:
            with httpx2.Client(timeout=3, trust_env=False) as client:
                for _ in range(150):
                    if process.poll() is not None:
                        pytest.fail("隔离实例提前退出")
                    try:
                        response = client.get(settings.origin + "/mcp")
                        assert response.status_code == 401
                        break
                    except httpx2.ConnectError:
                        time.sleep(0.1)
                else:
                    pytest.fail("等待启动超时")
                assert runtime.running(home, "server")
                assert client.post(settings.origin + "/other").status_code == 401
                url = settings.origin + settings.deployment.path
                assert (
                    client.post(
                        url, headers={"Host": "unknown.example.org"}, json={}
                    ).status_code
                    == 421
                )
                assert (
                    client.post(
                        url, headers={"Origin": "https://other.example.org"}, json={}
                    ).status_code
                    == 403
                )
                assert "10 项工具" in doctor.probe(settings, settings.origin)
                assert (
                    subprocess.run(
                        command, capture_output=True, check=False, timeout=15
                    ).returncode
                    != 0
                )
        finally:
            process.terminate()
            process.wait(timeout=10)
    for _ in range(60):
        if not runtime.running(home, "server"):
            break
        time.sleep(0.05)
    assert not runtime.running(home, "server")
    assert settings.deployment.path not in (home / "logs/server.log").read_text(
        encoding="utf8"
    )


def test_doctor_success(
    home: Path,
    settings: Installation,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    calls = []

    def request(req: httpx2.Request) -> httpx2.Response:
        calls.append(req.url.host)
        if req.method == "GET":
            assert req.url.path == "/mcp"
            return httpx2.Response(
                401,
                headers={
                    runtime.PROOF: runtime.proof(
                        settings, req.headers[runtime.CHALLENGE]
                    )
                },
            )
        assert req.url.path == settings.deployment.path
        data = json.loads(req.content)
        if data["method"] == "notifications/initialized":
            return httpx2.Response(202)
        result = (
            {"protocolVersion": "2025-11-25", "serverInfo": {"version": doctor.VERSION}}
            if data["method"] == "initialize"
            else {"tools": [{"name": t.name} for t in 注册表_类(settings).工具]}
        )
        return httpx2.Response(
            200, json={"jsonrpc": "2.0", "id": data["id"], "result": result}
        )

    client = httpx2.Client
    monkeypatch.setattr(
        httpx2,
        "Client",
        lambda **kwargs: client(
            transport=httpx2.MockTransport(request), trust_env=False
        ),
    )
    monkeypatch.setattr(doctor.autostart, "manage", lambda *args: {"server": "Running"})
    assert cli.main(["doctor"]) == 0
    output = capsys.readouterr().out
    assert "https://" + settings.deployment.domain + settings.deployment.path in output
    assert calls == ["127.0.0.1"] * 4 + [settings.deployment.domain] * 4


@pytest.mark.parametrize("status", [401, 403, 421, 502, 530, 301, 200])
def test_does_not_send_key_to_wrong_server(
    status: int,
    settings: Installation,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    def request(req: httpx2.Request) -> httpx2.Response:
        assert req.method == "GET" and req.url.path == "/mcp"
        return httpx2.Response(status, headers={"location": "https://example.org"})

    client = httpx2.Client
    monkeypatch.setattr(
        httpx2,
        "Client",
        lambda **kwargs: client(
            transport=httpx2.MockTransport(request), trust_env=False
        ),
    )
    monkeypatch.setattr(doctor.autostart, "manage", lambda *args: {"server": "Absent"})
    assert cli.main(["doctor"]) == 1
    output = capsys.readouterr()
    assert "FAIL" in output.out
    assert settings.deployment.path not in output.out + output.err


@pytest.mark.parametrize(
    "failure", [401, 403, 421, 502, 530, 302, "html", "error", "list"]
)
def test_reject_invalid_mcp_after_proof(
    failure: int | str,
    settings: Installation,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    posted = []

    def request(req: httpx2.Request) -> httpx2.Response:
        if req.method == "GET":
            return httpx2.Response(
                401,
                headers={
                    runtime.PROOF: runtime.proof(
                        settings, req.headers[runtime.CHALLENGE]
                    )
                },
            )
        assert req.url.path == settings.deployment.path
        posted.append(req.url.host)
        if isinstance(failure, int):
            return httpx2.Response(
                failure,
                headers={"Location": "https://example.org"},
                text=settings.deployment.path,
            )
        if failure == "html":
            return httpx2.Response(200, text="<html>Login</html>")
        if failure == "error":
            return httpx2.Response(
                200,
                json={
                    "id": 1,
                    "jsonrpc": "2.0",
                    "error": {"message": settings.deployment.path},
                },
            )
        data = json.loads(req.content)
        if "id" not in data:
            return httpx2.Response(202)
        result = (
            {"protocolVersion": "2025-11-25", "serverInfo": {"version": doctor.VERSION}}
            if data["id"] == 1
            else {"tools": []}
        )
        return httpx2.Response(
            200, json={"id": data["id"], "jsonrpc": "2.0", "result": result}
        )

    client = httpx2.Client
    monkeypatch.setattr(
        httpx2,
        "Client",
        lambda **kwargs: client(
            transport=httpx2.MockTransport(request), trust_env=False
        ),
    )
    monkeypatch.setattr(doctor.autostart, "manage", lambda *args: {"server": "Running"})
    assert cli.main(["doctor"]) == 1
    assert settings.deployment.domain in posted
    output = capsys.readouterr()
    assert (
        "FAIL" in output.out and settings.deployment.path not in output.out + output.err
    )


def test_doctor_distinguishes_active_client_and_stale_task(
    home: Path,
    settings: Installation,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    monkeypatch.setattr(doctor, "probe", lambda *_: "ok")
    monkeypatch.setattr(
        doctor.autostart,
        "manage",
        lambda *_: {"server": "Running", "tunnel": "Running"},
    )
    assert cli.main(["doctor"]) == 1
    assert "旧隧道" in capsys.readouterr().out
    settings.deployment.mode = "tailscale-funnel"
    settings.deployment.client = sys.executable
    settings.deployment.domain = "my-node.example.ts.net"
    settings.服务.允许主机 = [settings.deployment.domain]
    settings.write(home)
    with runtime.role_lock(home / "logs/tunnel.lock"):
        assert cli.main(["doctor"]) == 1
        assert settings.deployment.path not in capsys.readouterr().out
        with runtime.role_lock(home / "logs/client.lock"):
            assert cli.main(["doctor"]) == 0
            assert settings.deployment.path in capsys.readouterr().out


def test_fail_closed(
    home: Path,
    settings: Installation,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    monkeypatch.setattr(doctor, "probe", lambda *_: "ok")
    monkeypatch.setattr(doctor.autostart, "manage", lambda *args: {"server": "Stopped"})
    assert cli.main(["doctor"]) == 1
    assert settings.deployment.path not in capsys.readouterr().out
    monkeypatch.setattr(
        doctor.autostart,
        "manage",
        lambda *args: {"server": "Running", "tunnel": "Running"},
    )
    settings.deployment.mode = "tailscale-funnel"
    settings.deployment.client = sys.executable
    assert doctor.doctor(home, settings) == 1
    assert settings.deployment.path not in capsys.readouterr().out
