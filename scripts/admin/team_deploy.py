"""通过 Cloudflare REST API 部署。脚本权限只在部署进程使用，Worker 只持有发号凭据。"""

import json
import os
import re
import secrets
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from scripts.admin import team_store
from shared.deploy.config import domain_name
from shared.deploy.paths import ROOT, SetupError
from shared.deploy.team_io import NoRedirect, private_input

BASE = "https://api.cloudflare.com/client/v4"
SOURCE = ROOT / "services/team-provisioner"


class Provider:
    def __init__(self, token: str):
        self.token = token
        self.opener = build_opener(NoRedirect())

    def call(
        self,
        method: str,
        path: str,
        data: dict | bytes | None = None,
        *,
        mime: str = "application/json",
        missing: bool = False,
    ):
        request = Request(
            BASE + path,
            method=method,
            headers={"Authorization": "Bearer " + self.token, "Content-Type": mime},
            data=json.dumps(data).encode() if isinstance(data, dict) else data,
        )
        try:
            with self.opener.open(request, timeout=45) as response:
                doc = json.load(response)
        except HTTPError as exc:
            exc.close()
            if missing and exc.code == 404:
                return None
            raise SetupError(
                f"Cloudflare {method} {path.split('?')[0].split('/')[-1]} HTTP {exc.code}，请核对权限或区域。"
            ) from None
        except (ValueError, OSError):
            raise SetupError("Cloudflare 请求未确认，先核实状态再重试。") from None
        if (
            not doc.get("success")
            or "result" not in doc
            or (doc.get("result_info") or {}).get("total_pages", 1) > 1
        ):
            raise SetupError("Cloudflare 响应不完整，请在管理控制台核查。")
        return doc["result"]


def upload(state: dict, provision: str, first: bool) -> tuple[bytes, str]:
    boundary = secrets.token_hex(24)
    fields = {
        "ACCOUNT": state["account"],
        "ZONE": state["zone"],
        "DOMAIN": state["domain"],
        "PREFIX": state["script"] + "-",
        "CF_TOKEN": provision,
        "ADMIN_HASH": team_store.fingerprint(state["admin"]),
    }
    if not provision:
        if first:
            raise SetupError("首次部署必须提供发号凭据。")
        del fields["CF_TOKEN"], fields["ADMIN_HASH"]
    bindings = [
        {
            "type": "secret_text"
            if name in ("CF_TOKEN", "ADMIN_HASH")
            else "plain_text",
            "name": name,
            "text": value,
        }
        for name, value in fields.items()
    ]
    bindings.append(
        {
            "type": "durable_object_namespace",
            "name": "REGISTRY",
            "class_name": "Registry",
        }
    )
    metadata: dict = {
        "main_module": "worker.mjs",
        "compatibility_date": "2025-11-01",
        "bindings": bindings,
        "observability": {"enabled": False},
    }
    if not provision:
        metadata["keep_bindings"] = ["secret_text"]
    if first:
        metadata["migrations"] = {
            "new_tag": "registry-v1",
            "steps": [{"new_sqlite_classes": ["Registry"]}],
        }
    parts = []
    for name in ("metadata", "worker.mjs", "cloudflare.mjs"):
        header = f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
        if name == "metadata":
            header += "\r\nContent-Type: application/json"
            body = json.dumps(metadata).encode()
        else:
            header += (
                f'; filename="{name}"\r\nContent-Type: application/javascript+module'
            )
            body = (SOURCE / name).read_bytes()
        parts.append((header + "\r\n\r\n").encode() + body + b"\r\n")
    return b"".join(
        parts
    ) + f"--{boundary}--\r\n".encode(), "multipart/form-data; boundary=" + boundary


def token(name: str, window: bool) -> str:
    value = os.environ.pop(name, "") or private_input(name, window)
    if not re.fullmatch(r"[A-Za-z0-9_-]{30,180}", value):
        raise SetupError("需要限权 API Token，不能使用 Tunnel Token。")
    return value


def verify_scope(
    domain: str, state: dict, provision: str, api: Provider
) -> tuple[str, str]:
    if provision == api.token:
        raise SetupError("请分别创建部署和发号两条限权凭据。")
    runtime = Provider(provision)
    zones = runtime.call("GET", "/zones?" + urlencode({"name": domain}))
    if (
        not isinstance(zones, list)
        or len(zones) != 1
        or zones[0]["name"] != domain
        or zones[0]["status"] != "active"
    ):
        raise SetupError("未找到唯一、已激活的目标区域。")
    account = zones[0]["account"]["id"]
    zone = zones[0]["id"]
    if not all(re.fullmatch("[a-f0-9]{32}", s) for s in (zone, account)):
        raise SetupError("区域或账户 ID 异常。")
    if state and (state["account"] != account or state["zone"] != zone):
        raise SetupError("账号或区域已变化，拒绝覆盖。")
    # 在部署前单独核对运行凭据的读取范围。
    runtime.call(
        "GET",
        f"/zones/{zone}/dns_records?name=gc-check-{secrets.token_hex(8)}.{domain}",
    )
    runtime.call(
        "GET",
        f"/accounts/{account}/cfd_tunnel?is_deleted=false&name=gc-check-{secrets.token_hex(8)}",
    )
    return zone, account


def deploy(
    directory: Path,
    state: dict,
    domain: str,
    window: bool,
    *,
    keep_runtime: bool = False,
) -> dict:
    domain = domain_name(domain or state.get("domain", ""))
    if state and domain != state["domain"]:
        raise SetupError("不能将已有管理配置改绑其他区域。")
    if keep_runtime and not state.get("code"):
        raise SetupError("首次部署必须提供发号凭据。")
    api = Provider(token("GC_DEPLOY_TOKEN", window))
    if keep_runtime:
        provision = ""
        account, zone = state["account"], state["zone"]
    else:
        provision = token("GC_PROVISION_TOKEN", window)
        zone, account = verify_scope(domain, state, provision, api)
    workers = f"/accounts/{account}/workers"
    entry = api.call("GET", workers + "/subdomain", missing=True)
    if not entry or not entry.get("subdomain"):
        if state:
            raise SetupError("账号未启用原 workers.dev 地址。")
        entry = api.call(
            "PUT", workers + "/subdomain", {"subdomain": "team-" + secrets.token_hex(8)}
        )
    if not isinstance(entry, dict):
        raise SetupError("未取得 workers.dev 地址。")
    subdomain = entry["subdomain"]
    if not re.fullmatch(r"[a-z0-9-]{1,63}", subdomain) or (
        state and subdomain != state["subdomain"]
    ):
        raise SetupError("workers.dev 子域名异常，拒绝覆盖。")
    script = state.get("script") or "gc-team-" + secrets.token_hex(8)
    path = workers + "/scripts/" + script
    current = api.call("GET", path + "/settings", missing=True)
    if current is not None and (
        not state
        or not any(
            b.get("name") == "REGISTRY" and b.get("class_name") == "Registry"
            for b in current.get("bindings", [])
        )
    ):
        raise SetupError("拒绝覆盖未识别的 Worker。")
    if not state:
        state = {
            "domain": domain,
            "account": account,
            "zone": zone,
            "script": script,
            "subdomain": subdomain,
            "server": f"https://{script}.{subdomain}.workers.dev",
            "admin": secrets.token_urlsafe(32),
        }
        team_store.write(directory, state)
    if current is None and state.get("code"):
        raise SetupError("已部署的 Worker 消失，请先检查设备登记和历史资源。")
    if keep_runtime and current is not None:
        names = {b["name"] for b in current["bindings"] if b["type"] == "secret_text"}
        if names != {"CF_TOKEN", "ADMIN_HASH"}:
            raise SetupError("现有 Worker 的保密绑定与本项目不符。")
    body, mime = upload(state, provision, current is None)
    result = api.call("PUT", path, body, mime=mime)
    if not isinstance(result, dict) or result.get("id") != script:
        raise SetupError("Worker 标识不匹配。")
    settings = api.call(
        "POST", path + "/subdomain", {"enabled": True, "previews_enabled": False}
    )
    if not isinstance(settings, dict) or not settings.get("enabled"):
        raise SetupError("Worker 未获得访问地址。")
    return state
