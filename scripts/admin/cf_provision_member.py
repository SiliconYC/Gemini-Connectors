"""管理员专用。管理员凭据只从当前进程环境读取，响应正文永不进入错误消息。"""

import argparse
import base64
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://api.cloudflare.com/client/v4"
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


class ProvisionError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProvisionError("API 发生重定向，未转发凭据。")


class Cloudflare:
    def __init__(self, token: str):
        self.token = token
        self.opener = build_opener(NoRedirect())

    def call(self, method: str, path: str, body: dict | None = None) -> Any:
        request = Request(
            BASE + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
            },
        )
        try:
            with self.opener.open(request, timeout=25) as response:
                document = json.load(response)
        except HTTPError as exc:
            raise ProvisionError(
                f"Cloudflare {method} 返回 {exc.code}，请检查授权范围与资源状态。"
            ) from None
        except (OSError, ValueError):
            raise ProvisionError(
                f"Cloudflare {method} 未取得有效响应，重跑前请核对控制台。"
            ) from None
        if (
            not isinstance(document, dict)
            or document.get("success") is not True
            or "result" not in document
        ):
            raise ProvisionError("Cloudflare 操作失败，未输出凭据。")
        if (document.get("result_info") or {}).get("total_pages", 1) > 1:
            raise ProvisionError("匹配记录超过一页，请核对域名和隧道。")
        return document["result"]


def one(items: list, kind: str) -> dict | None:
    if (
        not isinstance(items, list)
        or len(items) > 1
        or (items and (not isinstance(items[0], dict) or not items[0]))
    ):
        raise ProvisionError(f"{kind} 记录不唯一，拒绝修改。")
    return items[0] if items else None


def employee_repo(value: str | None) -> str:
    if not value:
        result = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=Path(__file__).resolve().parents[2],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        value = result.stdout.strip().replace("git@github.com:", "https://github.com/")
    if not re.fullmatch(r"https://github\.com/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", value):
        raise ProvisionError("请用 --repo 指定不带凭据的 GitHub HTTPS 仓库地址。")
    return value


def message(repo: str, system: str, domain: str, token: str) -> str:
    setup = (
        r"powershell.exe -NoProfile -File .\Gemini-Connectors\scripts\setup.ps1"
        if system == "win"
        else "sh ./Gemini-Connectors/scripts/setup.sh"
    )
    return (
        f"仅将本段交给本机 AI Agent。请阅读 {repo.removesuffix('.git')}/blob/main/docs/guides/team-agent.md "
        "并按「管理员单独发号」流程准备环境。\n\n"
        "以下内容仅供本人使用，请勿发给 Agent。\n"
        f"你的专属域名：{domain}\nTunnel Token（仅限本人此设备使用，请勿转发）：{token}\n"
        "安装 Git 与 Python 3.11+ 后，在准备放置工具的目录依次运行以下两行：\n"
        f"git clone {repo} Gemini-Connectors\n"
        f"{setup} init --mode cloudflare-token --domain {domain} --autostart\n"
        "选择项目目录，按需授权，在隐藏提示处粘贴上面的 Token。体检通过后将最后的 HTTPS 地址填入 Gemini → Connectors → Custom App。"
    )


def verify_ingress(config: dict, domain: str) -> bool:
    if (
        not isinstance(config, dict)
        or set(config) - {"ingress", "warp-routing", "originRequest"}
        or config.get("originRequest")
        or (config.get("warp-routing") or {}).get("enabled")
    ):
        raise ProvisionError("隧道存在额外配置，拒绝接管或删除。")
    rules = config.get("ingress", [])
    if not rules or rules == [{"service": "http_status:404"}]:
        return False
    if (
        len(rules) != 2
        or rules[0].get("hostname") != domain
        or rules[0].get("service") != "http://127.0.0.1:8765"
        or rules[0].get("path")
        or rules[1].get("service") != "http_status:404"
        or rules[1].get("hostname")
        or rules[1].get("path")
        or any(
            rule.get("originRequest")
            or set(rule) - {"hostname", "service", "path", "originRequest"}
            for rule in rules
        )
    ):
        raise ProvisionError("同名隧道已有其他路由，拒绝接管或删除。")
    return True


def verify_record(record: dict, host: str, target: str) -> None:
    if (
        not re.fullmatch(r"[a-fA-F0-9]{32}", record.get("id", ""))
        or record.get("name") != host
        or record.get("type") != "CNAME"
        or record.get("content", "").rstrip(".") != target
        or record.get("proxied") is not True
    ):
        raise ProvisionError("DNS 与专属隧道不匹配，拒绝覆盖或删除。")


def provision(
    api: Cloudflare,
    account: str,
    zone: str,
    domain: str,
    member: str,
    system: str,
    revoke: bool = False,
    repo: str | None = None,
) -> str:
    if not all(re.fullmatch(r"[a-fA-F0-9]{32}", v) for v in (account, zone)):
        raise ProvisionError("需要有效的 Cloudflare Account ID 和 Zone ID。")
    domain = domain.lower().removesuffix(".")
    if (
        not re.fullmatch(LABEL, member)
        or system not in ("win", "mac", "linux")
        or "." not in domain
        or not all(re.fullmatch(LABEL, part) for part in domain.split("."))
    ):
        raise ProvisionError("成员标识须为小写 DNS 标签，主域名不含协议和路径。")
    name = f"easy-toolbox-{member}-{system}"
    host = f"mcp-{member}-{system}.{domain}"
    if len(host) > 253 or len(host.split(".")[0]) > 63:
        raise ProvisionError("生成的子域名过长。")
    if not revoke:
        repo = employee_repo(repo)
    tunnels = f"/accounts/{account}/cfd_tunnel"
    records = f"/zones/{zone}/dns_records"
    tunnel = one(
        api.call(
            "GET", tunnels + "?" + urlencode({"name": name, "is_deleted": "false"})
        ),
        "隧道",
    )
    record = one(api.call("GET", records + "?" + urlencode({"name": host})), "DNS")
    if not tunnel:
        if record:
            raise ProvisionError("DNS 已被占用，未创建或删除任何资源。")
        if revoke:
            return "该成员的隧道和 DNS 均不存在。"
        tunnel = api.call("POST", tunnels, {"name": name, "config_src": "cloudflare"})
        configured = False
    else:
        configured = True
    if (
        tunnel.get("name") != name
        or tunnel.get("deleted_at")
        or tunnel.get("account_tag", account) != account
        or tunnel.get("tun_type", "cfd_tunnel") != "cfd_tunnel"
        or not (
            tunnel.get("config_src") == "cloudflare"
            or ("config_src" not in tunnel and tunnel.get("remote_config") is True)
        )
    ):
        raise ProvisionError("同名隧道并非可管理的远程隧道。")
    uid = tunnel["id"]
    if not re.fullmatch(r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}", uid):
        raise ProvisionError("隧道 ID 不合法。")
    path = f"{tunnels}/{uid}"
    target = uid + ".cfargotunnel.com"
    if record:
        verify_record(record, host, target)
    if configured:
        current = api.call("GET", path + "/configurations")
        configured = verify_ingress(current["config"], host)
    if revoke:
        if not configured:
            raise ProvisionError("缺少成员路由，无法确认归属，请在控制台核实。")
        # 先吊销旧凭据，再断开副本，避免客户端在删除间隙自动重连。
        api.call(
            "PATCH",
            path,
            {"tunnel_secret": base64.b64encode(secrets.token_bytes(32)).decode()},
        )
        if record:
            api.call("DELETE", records + "/" + record["id"])
        api.call("DELETE", path + "/connections")
        api.call("DELETE", path)
        return f"已吊销 {host} 并删除专属隧道。请同步断开 Gemini 应用。"
    if not configured:
        updated = api.call(
            "PUT",
            path + "/configurations",
            {
                "config": {
                    "ingress": [
                        {"hostname": host, "service": "http://127.0.0.1:8765"},
                        {"service": "http_status:404"},
                    ]
                }
            },
        )
        if not verify_ingress(updated["config"], host):
            raise ProvisionError("未确认专属回源，已停止发号。")
    if not record:
        created = api.call(
            "POST",
            records,
            {"type": "CNAME", "name": host, "content": target, "proxied": True},
        )
        verify_record(created, host, target)
    token = api.call("GET", path + "/token")
    try:
        data = json.loads(base64.b64decode(token, validate=True))
        if (
            not isinstance(data, dict)
            or data.get("t") != uid
            or data.get("a") != account
            or not data.get("s")
        ):
            raise ValueError
    except (ValueError, TypeError):
        raise ProvisionError("隧道凭据与当前成员不匹配，拒绝输出。") from None
    assert repo
    return message(repo, system, host, token)


def main() -> int:
    parser = argparse.ArgumentParser(description="为每位成员的每台设备分配独立隧道")
    parser.add_argument("--member", required=True)
    parser.add_argument("--os", required=True, choices=("win", "mac", "linux"))
    parser.add_argument("--repo", help="员工使用的 GitHub 仓库 URL，默认读取 origin")
    parser.add_argument(
        "--revoke", action="store_true", help="断开副本并永久删除对应 DNS 和隧道"
    )
    args = parser.parse_args()
    try:
        token = os.environ.pop("CF_API_TOKEN", "")
        if not token:
            raise ProvisionError("缺少临时环境变量 CF_API_TOKEN。")
        print(
            provision(
                Cloudflare(token),
                os.environ["CF_ACCOUNT_ID"],
                os.environ["CF_ZONE_ID"],
                os.environ["CF_DOMAIN"],
                args.member,
                args.os,
                args.revoke,
                args.repo,
            )
        )
        return 0
    except ProvisionError as exc:
        print(str(exc), file=sys.stderr)
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        OSError,
        subprocess.SubprocessError,
    ):
        print(
            "请核对环境变量、API 响应和控制台现有资源，未输出管理员凭据。",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
