"""团队员工流程只用临时注册表替身与临时目录。"""

import base64
import io
import json
import os
import secrets
import sys
import uuid
from http.client import HTTPMessage
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request

import pytest

from scripts import bootstrap
from scripts.admin import team_store
from shared.deploy import cli, team, team_io
from shared.deploy.config import load, reveal
from shared.deploy.paths import SetupError

SERVER = "https://apply.example.com"
JOIN = ["team", "join", "--non-interactive", "--no-autostart"]


class Service:
    def __init__(self):
        self.devices = {}
        self.code = team_store.generate()
        self.lose = False
        self.registrations = 0

    def post(self, server, action, credential, **body):
        assert server == SERVER
        if action == "status":
            return self.devices.get(credential, {"state": "absent"})
        if action == "leave":
            self.devices.pop(credential, None)
            return {"removed": True}
        assert action == "join"
        if credential != self.code:
            raise SetupError("口令错误。")
        key = body["device"]
        if key not in self.devices:
            self.registrations += 1
            uid = secrets.token_hex(12)
            self.devices[key] = {
                "id": uid,
                "state": "active",
                "host": "mcp-" + uid + ".example.com",
            }
        if self.lose:
            self.lose = False
            raise SetupError("中途断网。")
        token = base64.b64encode(
            json.dumps(
                {
                    "a": secrets.token_hex(16),
                    "s": secrets.token_hex(16),
                    "t": str(uuid.uuid4()),
                }
            ).encode()
        ).decode()
        return {**self.devices[key], "token": token}


@pytest.fixture
def service(monkeypatch):
    fake = Service()
    monkeypatch.setattr(team, "post", fake.post)
    monkeypatch.setattr(team.providers, "discover", lambda *_: sys.executable)
    monkeypatch.setenv("GC_TEAM_CODE", fake.code)
    return fake


def first(home):
    return [
        *JOIN,
        "--server",
        SERVER,
        "--workspace",
        f"main={home.parent / 'my-project'}",
    ]


def test_join_repeat_permissions_and_leave(
    home: Path, service: Service, monkeypatch, capsys
):
    assert cli.main(first(home)) == 0
    assert "GC_TEAM_CODE" not in os.environ
    cfg = load(home)
    assert not cfg.工作区["main"].可写
    assert cfg.服务.允许主机 == [cfg.deployment.domain]
    path = cfg.deployment.path
    stored = (home / "config.json").read_bytes()
    service.code = team_store.generate()
    assert cli.main(JOIN) == 0 and (home / "config.json").read_bytes() == stored
    assert cli.main(["team", "status"]) == 0
    assert cli.main(["init", "--mode", "manual", "--non-interactive"]) == 1
    assert cli.main([*JOIN, "--write", "main"]) == 0
    cfg = load(home)
    assert cfg.工作区["main"].可写 and cfg.deployment.path == path
    assert len(service.devices) == service.registrations == 1
    assert cli.main([*JOIN, "--rotate-path"]) == 0
    assert load(home).deployment.path != path
    assert load(home).deployment.domain == cfg.deployment.domain
    log = capsys.readouterr().out
    for value in (
        service.code,
        reveal(cfg.deployment.credential),
        cfg.deployment.path,
        next(iter(service.devices)),
    ):
        assert value not in log
    receipt = home / "team.json"
    assert service.code not in receipt.read_text()
    if os.name == "nt":
        assert next(iter(service.devices)) not in receipt.read_text()
    else:
        assert receipt.stat().st_mode & 0o777 == 0
    calls = []
    monkeypatch.setattr(team.autostart, "manage", lambda *a: calls.append(a))
    assert cli.main(["team", "leave", "--yes"]) == 0
    assert calls == [(home, "cloudflare-token", "uninstall")]
    assert not receipt.exists() and not service.devices
    new = load(home)
    assert new.deployment.mode == "manual" and new.deployment.path != path
    assert new.工作区 == cfg.工作区 and new.服务.允许主机 == []


def test_recover_lost_reply_and_reset(home: Path, service: Service, monkeypatch):
    service.lose = True
    assert cli.main(first(home)) == 1
    assert not (home / "config.json").exists() and team.receipt(home)["pending"]
    monkeypatch.setenv("GC_TEAM_CODE", service.code)
    assert cli.main(first(home)) == 0 and service.registrations == 1
    original = load(home)
    service.devices.clear()
    assert cli.main(["team", "status"]) == 1
    service.lose = True
    monkeypatch.setenv("GC_TEAM_CODE", service.code)
    assert cli.main(JOIN) == 1
    assert load(home) == original
    monkeypatch.setenv("GC_TEAM_CODE", service.code)
    assert cli.main(JOIN) == 0 and service.registrations == 2
    new = load(home)
    assert new.deployment.path != original.deployment.path
    assert new.deployment.domain != original.deployment.domain
    assert new.工作区 == original.工作区


def test_validate_before_issue(home: Path, service: Service, monkeypatch):
    assert cli.main([*first(home), "--git-write", "missing"]) == 1
    assert not service.devices and not team.receipt(home)
    monkeypatch.setenv("GC_TEAM_CODE", service.code)
    assert cli.main(first(home)) == 0
    old = (home / "config.json").read_bytes()
    assert cli.main([*JOIN, "--server", "https://other.example.org"]) == 1
    assert (home / "config.json").read_bytes() == old


def test_preserve_independent_install(home: Path, service: Service, settings):
    prior = (home / "config.json").read_bytes()
    assert cli.main(first(home)) == 1
    assert cli.main(["team", "leave", "--yes"]) == 1
    assert (home / "config.json").read_bytes() == prior
    assert not service.devices


def test_leave_after_moving_workspace(home: Path, service: Service, monkeypatch):
    assert cli.main(first(home)) == 0
    (home.parent / "my-project").rename(home.parent / "moved")
    calls = []
    monkeypatch.setattr(team.autostart, "manage", lambda *args: calls.append(args))
    assert cli.main(["team", "leave", "--yes"]) == 0
    assert not service.devices and not team.receipt(home)
    assert calls == [(home, "cloudflare-token", "uninstall")]
    config = json.loads((home / "config.json").read_bytes())
    assert config["deployment"]["mode"] == "manual"
    assert not config["deployment"]["credential"]
    with pytest.raises(SetupError):
        load(home)


def test_default_autostart_and_redacted_url(
    home: Path, service: Service, monkeypatch, capsys
):
    calls = []
    monkeypatch.setattr(team.autostart, "manage", lambda *a: calls.append(a))
    monkeypatch.setattr(
        team,
        "doctor",
        lambda *_a, **kw: 0 if kw["redact"] and kw["require_auto"] else 1,
    )
    monkeypatch.setattr(team, "copy_private", calls.append)
    assert (
        cli.main([*[a for a in first(home) if a != "--no-autostart"], "--copy-url"])
        == 0
    )
    dep = load(home).deployment
    assert calls == [
        (home, "cloudflare-token", "install"),
        "https://" + dep.domain + dep.path,
    ]
    assert dep.path not in capsys.readouterr().out
    assert cli.main(["team", "copy-url"]) == 1
    assert len(calls) == 2


@pytest.mark.parametrize(
    "server",
    [
        "http://example.org",
        "https://example.org?x",
        "https://login@example.org",
        "https://example.org/api",
        "https://localhost",
        "https://127.0.0.1",
        "https://example.org:80",
    ],
)
def test_bad_endpoint(server):
    with pytest.raises(SetupError):
        team_io.endpoint(server)


def test_private_post(monkeypatch):
    value = team_store.generate()

    class Fake:
        def open(self, req, timeout):
            assert req.full_url == SERVER + "/v1/join"
            assert req.get_header("User-agent").startswith("Gemini-Connectors/")
            assert req.get_header("Authorization") == "Bearer " + value
            raise HTTPError(
                req.full_url,
                401,
                value,
                HTTPMessage(),
                io.BytesIO(json.dumps({"error": value}).encode()),
            )

    monkeypatch.setattr(team_io, "build_opener", lambda *_: Fake())
    with pytest.raises(SetupError, match="401") as e:
        team_io.post(SERVER, "join", value)
    assert value not in str(e.value)
    with pytest.raises(SetupError):
        team_io.NoRedirect().redirect_request(
            Request(SERVER), io.BytesIO(), 302, "", HTTPMessage(), SERVER
        )


def test_team_bootstrap_secrets(home: Path, monkeypatch):
    for name in ("GC_TEAM_CODE", "GC_DEPLOY_TOKEN", "GC_PROVISION_TOKEN"):
        monkeypatch.setenv(name, secrets.token_urlsafe())

    def prepare(cmd, env, check):
        if "venv" in cmd:
            (home / "runtime").mkdir(exist_ok=True)
        assert not bootstrap.public_env().keys() & {
            "GC_PROVISION_TOKEN",
            "GC_TEAM_CODE",
            "GC_DEPLOY_TOKEN",
        }
        assert all(
            k not in env
            for k in ("GC_TEAM_CODE", "GC_DEPLOY_TOKEN", "GC_PROVISION_TOKEN")
        )

    seen = []
    monkeypatch.setattr(bootstrap.subprocess, "run", prepare)
    monkeypatch.setattr(
        bootstrap.subprocess, "call", lambda cmd, env: seen.append(env) or 0
    )
    assert bootstrap.bootstrap(["team", "join"]) == 0
    assert "GC_TEAM_CODE" in seen[0] and not {
        "GC_DEPLOY_TOKEN",
        "GC_PROVISION_TOKEN",
    }.intersection(seen[0])
    for commands, wanted in [
        (["doctor"], set()),
        (["deploy"], {"GC_PROVISION_TOKEN", "GC_DEPLOY_TOKEN"}),
        (["deploy", "--keep-runtime"], {"GC_DEPLOY_TOKEN"}),
    ]:
        assert bootstrap.bootstrap(["admin", *commands]) == 0
        assert {"GC_TEAM_CODE", "GC_PROVISION_TOKEN", "GC_DEPLOY_TOKEN"}.intersection(
            seen[-1]
        ) == wanted
