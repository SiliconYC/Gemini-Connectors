"""管理员流程。本地状态隔离，禁止触碰真实钥匙串、桌面或 Cloudflare。"""

import base64
import json
import os
import secrets
import sys
import uuid
from pathlib import Path

import pytest

from scripts.admin import team, team_deploy, team_store
from shared.deploy import team as employee
from shared.deploy.config import protect
from shared.deploy.paths import SetupError


@pytest.fixture
def local(home: Path, monkeypatch):
    vault = {}

    def store(directory, value):
        if value is not None:
            vault[directory] = value
        return vault.get(directory, b"{}")

    monkeypatch.setattr(team_store, "_keychain", store)
    home.mkdir(mode=0o700, exist_ok=True)
    directory = home / "admin"
    state = {
        "domain": "example.com",
        "script": "testing",
        "subdomain": "unit",
        "server": "https://testing.unit.workers.dev",
        "account": secrets.token_hex(16),
        "zone": secrets.token_hex(16),
        "admin": secrets.token_urlsafe(),
        "code": team_store.generate(),
    }
    team_store.write(directory, state)
    assert team_store.read(directory) == state
    if sys.platform != "darwin":
        path = directory / "credentials.dat"
        if os.name == "nt":
            assert state["admin"] not in path.read_text()
        else:
            assert path.stat().st_mode & 0o077 == 0
    return team.Manager(directory, state)


class Registry:
    def __init__(self, admin):
        self.admin = admin
        self.state: dict = {
            "codeHash": team_store.fingerprint(admin.state["code"]),
            "devices": [],
            "version": 2,
            "locked": False,
        }
        self.fail = ""
        self.proof = ""
        self.keys = []

    def post(self, server, action, credential, **body):
        assert server == self.admin.state["server"]
        if action == "status":
            assert self.keys[-1] == credential
            return self.state["devices"][0]
        assert credential == self.admin.state["admin"]
        result = {}
        if action in ("admin/status", "admin/doctor"):
            return {**self.state, "devices": self.state["devices"].copy()}
        if "version" in body:
            assert body["version"] == self.state["version"]
        if action in ("admin/rotate", "admin/reset"):
            self.state.update(codeHash=body["codeHash"], locked=action == "admin/reset")
        elif action == "admin/finish":
            assert self.state["locked"] and not self.state["devices"]
            self.state["locked"] = False
        elif action == "admin/revoke":
            if self.fail == action:
                raise SetupError("temporary")
            self.state["devices"] = [
                d for d in self.state["devices"] if d["id"] != body["id"]
            ]
            result = {"removed": True}
        elif action == "admin/adopt":
            assert body["proof"] == self.proof and body["suffix"] == "alice-win"
            self.keys.append(body["device"])
            if not self.state["devices"]:
                self.state["devices"].append(
                    {
                        "id": secrets.token_hex(12),
                        "label": "admin-local",
                        "host": "mcp-alice-win.example.com",
                        "state": "active",
                    }
                )
            result = self.state["devices"][0]
        else:
            pytest.fail(action)
        self.state["version"] += 1
        if self.fail == action:
            raise SetupError("lost response")
        return result


@pytest.fixture
def registry(local, monkeypatch):
    reg = Registry(local)
    monkeypatch.setattr(team, "post", reg.post)
    monkeypatch.setattr(employee, "post", reg.post)
    return reg


def test_admin_rotation_and_private_invite(local, registry, monkeypatch, capsys):
    copied = []
    monkeypatch.setattr(
        team, "copy_private", lambda text, **opts: copied.append((text, opts))
    )
    assert team.main(["doctor"]) == 0
    assert team.main(["invite", "save"]) == 0
    invite = (local.directory / "team-invite.md").read_text(encoding="utf8")
    assert team.main(["invite", "copy"]) == 0
    assert copied.pop() == (invite, {"invitation": True})
    assert team.GUIDE in invite and local.state["server"] in invite
    old = local.state["code"]
    assert team.main(["code", "copy"]) == 0 and copied.pop() == (old, {})
    registry.fail = "admin/rotate"
    assert team.main(["code", "rotate"]) == 1
    saved = team_store.read(local.directory)
    assert saved["code"] == old and saved["candidate"] != old
    assert team.main(["code", "copy"]) == 0 and copied.pop() == (saved["candidate"], {})
    assert "candidate" not in team_store.read(local.directory)
    registry.fail = ""
    assert team.main(["code", "rotate"]) == 0
    new = copied.pop()[0]
    assert new != old and team_store.fingerprint(new) == registry.state["codeHash"]
    output = capsys.readouterr()
    for secret in (old, new, saved["candidate"], local.state["admin"]):
        assert secret not in invite + output.out + output.err


def test_reset_retries_without_reopening_or_rerotating(local, registry, monkeypatch):
    ids = [secrets.token_hex(12) for _ in range(2)]
    registry.state["devices"] = [
        {"id": i, "state": "active", "label": "sample"} for i in ids
    ]
    monkeypatch.setattr(
        team.sys, "stdin", type("TTY", (), {"isatty": lambda self: True})()
    )
    monkeypatch.setattr("builtins.input", lambda *_: "cancel")
    assert team.main(["reset-all"]) == 1
    assert team.main(["device", "revoke", ids[0]]) == 1
    assert not registry.state["locked"] and len(registry.state["devices"]) == 2
    prompts = []
    monkeypatch.setattr(team, "confirm", prompts.append)
    assert team.main(["device", "revoke", ids[0]]) == 0
    registry.fail = "admin/revoke"
    assert team.main(["reset-all"]) == 1 and registry.state["locked"]
    assert team.main(["doctor"]) == 1
    assert team.main(["code", "copy"]) == 1
    assert len(registry.state["devices"]) == 1
    current = registry.state["codeHash"]
    registry.fail = ""
    assert team.main(["reset-all"]) == 0
    assert not registry.state["locked"] and not registry.state["devices"]
    assert (
        registry.state["codeHash"]
        == current
        == team_store.fingerprint(team_store.read(local.directory)["code"])
    )
    assert prompts == [ids[0], "RESET 1", "RESET 1"]


def test_adopt_retry_preserves_original(home, settings, local, registry):
    assert team.main(["adopt-local"]) == 1
    token = base64.b64encode(
        json.dumps(
            {
                "a": local.state["account"],
                "t": str(uuid.uuid4()),
                "s": secrets.token_hex(16),
            }
        ).encode()
    ).decode()
    settings.deployment.mode = "cloudflare-token"
    settings.deployment.client = sys.executable
    settings.deployment.credential = protect(token)
    settings.write(home)
    original = (home / "config.json").read_bytes()
    registry.proof = team_store.fingerprint(token)
    registry.fail = "admin/adopt"
    assert team.main(["adopt-local"]) == 1
    assert "adoption" in team_store.read(local.directory)
    assert not employee.receipt(home)
    registry.fail = ""
    assert team.main(["adopt-local"]) == 0 and team.main(["adopt-local"]) == 0
    assert registry.keys[0] == registry.keys[1] and len(registry.keys) == 2
    assert len(registry.state["devices"]) == 1
    assert "adoption" not in team_store.read(local.directory)
    assert employee.receipt(home)["host"] == settings.deployment.domain
    assert (home / "config.json").read_bytes() == original


def metadata(payload):
    return json.loads(payload.split(b"\r\n\r\n", 1)[1].split(b"\r\n", 1)[0])


def test_worker_upload_credential_boundaries(local):
    runtime = secrets.token_urlsafe()
    payload, mime = team_deploy.upload(local.state, runtime, True)
    doc = metadata(payload)
    assert b"worker.test.mjs" not in payload and mime.startswith("multipart/form-data;")
    assert doc["migrations"]["steps"] == [{"new_sqlite_classes": ["Registry"]}]
    bindings = {
        b["name"]: b["text"] for b in doc["bindings"] if b["type"] == "secret_text"
    }
    assert bindings == {
        "CF_TOKEN": runtime,
        "ADMIN_HASH": team_store.fingerprint(local.state["admin"]),
    }
    assert all(local.state[k].encode() not in payload for k in ("admin", "code"))
    update, _ = team_deploy.upload(local.state, "", False)
    doc = metadata(update)
    assert "migrations" not in doc and doc["keep_bindings"] == ["secret_text"]
    assert runtime.encode() not in update and not any(
        b["type"] == "secret_text" for b in doc["bindings"]
    )
    with pytest.raises(SetupError):
        team_deploy.upload(local.state, "", True)


def test_update_only_with_checked_bindings(local, monkeypatch):
    state = local.state
    deploy = secrets.token_urlsafe()
    calls = []
    bindings = [
        {
            "name": "REGISTRY",
            "class_name": "Registry",
            "type": "durable_object_namespace",
        }
    ]

    def simulate(self, method, path, body=None, **opts):
        assert self.token == deploy
        calls.append(method)
        if path.endswith("/subdomain"):
            return {"subdomain": state["subdomain"], "enabled": True}
        if path.endswith("/settings"):
            return {"bindings": bindings}
        assert method == "PUT" and path.endswith("/" + state["script"])
        assert isinstance(body, bytes) and deploy.encode() not in body
        return {"id": state["script"]}

    monkeypatch.setattr(team_deploy.Provider, "call", simulate)

    def update():
        monkeypatch.setenv("GC_DEPLOY_TOKEN", deploy)
        return team_deploy.deploy(local.directory, state, "", False, keep_runtime=True)

    with pytest.raises(SetupError):
        update()
    assert calls == ["GET", "GET"]
    bindings.extend(
        {"name": n, "type": "secret_text"} for n in ("ADMIN_HASH", "CF_TOKEN")
    )
    assert update() == state and calls[-2:] == ["PUT", "POST"]
    assert "GC_DEPLOY_TOKEN" not in os.environ
    with pytest.raises(SetupError):
        team_deploy.deploy(
            local.directory, state, "another.example.org", False, keep_runtime=True
        )
    monkeypatch.setenv("GC_DEPLOY_TOKEN", deploy)
    monkeypatch.setenv("GC_PROVISION_TOKEN", deploy)
    with pytest.raises(SetupError):
        team_deploy.deploy(local.directory, state, "", False)
