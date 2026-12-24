"""只模拟传输层，检验管理员脚本的 HTTP 方法、参数、幂等和拒绝路径。"""

import base64
import io
import json
import secrets
import sys
import uuid
from email.message import Message
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from scripts.admin import cf_provision_member as admin


class MockAPI:
    def __init__(self):
        self.account = secrets.token_hex(16)
        self.zone = secrets.token_hex(16)
        self.key = secrets.token_urlsafe(32)
        self.tid = str(uuid.uuid4())
        self.member = "alice"
        self.tunnel: dict = {}
        self.config: dict = {}
        self.record: dict = {}
        self.calls: list[tuple[str, str]] = []
        self.token = base64.b64encode(
            json.dumps(
                {"a": self.account, "t": self.tid, "s": secrets.token_urlsafe()}
            ).encode()
        ).decode()

    def open(self, request: Request, timeout: int):
        assert request.get_header("Authorization") == "Bearer " + self.key
        assert timeout > 0 and request.full_url.startswith(admin.BASE + "/")
        method = request.get_method()
        parsed = urlsplit(request.full_url)
        path = parsed.path.removeprefix("/client/v4")
        query = parse_qs(parsed.query)
        self.calls.append((method, path))
        raw = request.data or b"{}"
        assert isinstance(raw, bytes)
        body = json.loads(raw)
        tunnels = f"/accounts/{self.account}/cfd_tunnel"
        item = tunnels + "/" + self.tid
        records = f"/zones/{self.zone}/dns_records"
        result: object = None
        if path == tunnels and method == "GET":
            assert query["is_deleted"] == ["false"]
            assert query["name"][0].startswith("easy-toolbox-alice-")
            result = [self.tunnel] if self.tunnel else []
        elif path == tunnels and method == "POST":
            assert body["config_src"] == "cloudflare"
            self.tunnel = {"id": self.tid, **body}
            result = self.tunnel
        elif path == item + "/configurations":
            if method == "PUT":
                self.config = body
            else:
                assert method == "GET"
            result = self.config
        elif path == records and method == "GET":
            assert query["name"][0].startswith("mcp-alice-")
            result = [self.record] if self.record else []
        elif path == records and method == "POST":
            self.record = {"id": secrets.token_hex(16), **body}
            result = self.record
        elif path == item + "/token" and method == "GET":
            result = self.token
        elif path == item and method == "PATCH":
            assert len(base64.b64decode(body["tunnel_secret"])) == 32
        elif path == records + "/" + self.record.get("id", "") and method == "DELETE":
            self.record = {}
        elif path == item + "/connections" and method == "DELETE":
            pass
        elif path == item and method == "DELETE":
            assert not self.record
            self.tunnel = {}
        else:
            pytest.fail(f"Unexpected operation {method} {path}")
        return io.BytesIO(json.dumps({"success": True, "result": result}).encode())

    def run(self, system="win", revoke=False):
        return admin.provision(
            admin.Cloudflare(self.key),
            self.account,
            self.zone,
            "example.com",
            self.member,
            system,
            revoke,
            "https://github.com/example/Gemini-Connectors.git",
        )


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> MockAPI:
    client = MockAPI()
    monkeypatch.setattr(admin, "build_opener", lambda *_: client)
    return client


@pytest.mark.parametrize("system", ["win", "mac", "linux"])
def test_provision_and_repeat(api: MockAPI, system: str):
    text = api.run(system)
    host = f"mcp-alice-{system}.example.com"
    assert api.key not in text and api.token in text and host in text
    assert (
        "git clone" in text and ("setup.ps1" if system == "win" else "setup.sh") in text
    )
    assert api.config == {
        "config": {
            "ingress": [
                {"hostname": host, "service": "http://127.0.0.1:8765"},
                {"service": "http_status:404"},
            ]
        }
    }
    assert api.record["content"] == api.tid + ".cfargotunnel.com"
    assert (
        api.record["type"] == "CNAME"
        and api.record["proxied"]
        and api.record["name"] == host
    )
    api.calls.clear()
    assert api.run(system) == text
    assert all(method == "GET" for method, _ in api.calls)


def test_revoke(api: MockAPI):
    api.run()
    api.calls.clear()
    assert api.token not in api.run(revoke=True)
    assert [op for op, _ in api.calls] == [
        "GET",
        "GET",
        "GET",
        "PATCH",
        "DELETE",
        "DELETE",
        "DELETE",
    ]
    assert not api.record and not api.tunnel
    assert "不存在" in api.run(revoke=True)


@pytest.mark.parametrize(
    "conflict",
    [
        "dns",
        "dns_id",
        "name",
        "local",
        "ingress",
        "another",
        "override",
        "warp",
        "account",
    ],
)
def test_no_takeover(api: MockAPI, conflict: str):
    api.run()
    if conflict == "dns":
        api.record["content"] = "other.example.org"
    elif conflict == "dns_id":
        api.record["id"] = "../"
    elif conflict == "account":
        api.tunnel["account_tag"] = secrets.token_hex(16)
    elif conflict == "override":
        api.config["config"]["ingress"][0]["originRequest"] = {
            "httpHostHeader": "unrelated.example.com"
        }
    elif conflict == "warp":
        api.config["config"]["warp-routing"] = {"enabled": True}
    elif conflict == "local":
        api.tunnel["config_src"] = "local"
    elif conflict == "name":
        api.tunnel["name"] = "unrelated"
    elif conflict == "ingress":
        api.config["config"]["ingress"][0]["hostname"] = "another.example.com"
    else:
        api.config["config"]["ingress"].insert(
            0, {"hostname": "another.example.com", "service": "http://127.0.0.1:8765"}
        )
    api.calls.clear()
    for revoke in (False, True):
        with pytest.raises(admin.ProvisionError):
            api.run(revoke=revoke)
    assert all(method == "GET" for method, _ in api.calls)


def test_resume_partial_provision(api: MockAPI):
    original = api.run()
    api.config = {"config": {"ingress": [{"service": "http_status:404"}]}}
    api.record = {}
    api.calls.clear()
    with pytest.raises(admin.ProvisionError, match="归属"):
        api.run(revoke=True)
    assert all(method == "GET" for method, _ in api.calls)
    assert api.run() == original
    assert [method for method, _ in api.calls if method != "GET"] == ["PUT", "POST"]
    api.record = {}
    assert "已吊销" in api.run(revoke=True)
    assert not api.tunnel


def test_dangling_dns_and_ambiguous_result(api: MockAPI):
    api.run()
    api.tunnel = {}
    api.calls.clear()
    for revoke in (True, False):
        with pytest.raises(admin.ProvisionError, match="占用"):
            api.run(revoke=revoke)
    assert all(method == "GET" for method, _ in api.calls)
    with pytest.raises(admin.ProvisionError):
        admin.one([api.record, api.record], "DNS")


def test_repo_validation():
    for repo in (
        "https://token@github.com/example/repo",
        "https://github.com/example/repo && echo",
        "file:///tmp/repo",
    ):
        with pytest.raises(admin.ProvisionError):
            admin.employee_repo(repo)


def test_invalid_member_and_token(api: MockAPI):
    api.member = "../"
    with pytest.raises(admin.ProvisionError):
        api.run()
    assert not api.calls
    api.member = "alice"
    api.token = base64.b64encode(b"{}").decode()
    with pytest.raises(admin.ProvisionError, match="不匹配"):
        api.run()


def test_admin_main_no_credentials_in_errors(
    api: MockAPI, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    for key, value in {
        "CF_ACCOUNT_ID": api.account,
        "CF_ZONE_ID": api.zone,
        "CF_DOMAIN": "example.com",
        "CF_API_TOKEN": api.key,
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "admin",
            "--member",
            "alice",
            "--os",
            "win",
            "--repo",
            "https://github.com/example/Gemini-Connectors.git",
        ],
    )

    def failed(req, timeout):
        raise HTTPError(req.full_url, 403, api.key, Message(), None)

    monkeypatch.setattr(api, "open", failed)
    assert admin.main() == 1
    output = capsys.readouterr()
    assert api.key not in output.err + output.out and "403" in output.err
