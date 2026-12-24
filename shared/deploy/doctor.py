"""对公网先验证回源，再发送受保护路径。错误输出只含阶段和状态。"""

import logging
import os
import subprocess
import time
from pathlib import Path

import httpx2

from shared.version import VERSION

from . import autostart
from .config import Installation
from .paths import SetupError
from .runtime import identify, running


def probe(settings: Installation, base: str) -> str:
    from src.registry import 注册表_类

    public = base.startswith("https://")
    with httpx2.Client(timeout=6, trust_env=public, follow_redirects=False) as client:
        identify(client, base, settings)
        url = base + settings.deployment.path
        headers = {"Accept": "application/json, text/event-stream"}

        def send(method: str, params: dict, request: int | None) -> dict:
            data: dict = {"jsonrpc": "2.0", "method": method, "params": params}
            if request is not None:
                data["id"] = request
            response = client.post(url, json=data, headers=headers)
            if not 200 <= response.status_code < 300:
                raise SetupError(f"{method} 返回 HTTP {response.status_code}")
            if request is None:
                return {}
            message = response.json()
            if (
                not isinstance(message, dict)
                or message.get("jsonrpc") != "2.0"
                or "error" in message
                or message.get("id") != request
                or not isinstance(message.get("result"), dict)
            ):
                raise SetupError(f"{method} 未返回有效 MCP 结果。")
            return message["result"]

        result = send(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "doctor", "version": VERSION},
            },
            1,
        )
        if (
            not isinstance(result.get("protocolVersion"), str)
            or not result["protocolVersion"]
        ):
            raise SetupError("MCP 初始化失败。")
        info = result.get("serverInfo")
        if not isinstance(info, dict) or info.get("version") != VERSION:
            raise SetupError("MCP 服务版本与当前程序不一致，请重启服务。")
        headers["MCP-Protocol-Version"] = result["protocolVersion"]
        send("notifications/initialized", {}, None)
        tools = send("tools/list", {}, 2).get("tools", [])
        expected = {item.name for item in 注册表_类(settings).工具}
        if (
            not isinstance(tools, list)
            or len(tools) != len(expected)
            or {t["name"] for t in tools} != expected
        ):
            raise SetupError("工具清单与本机配置不一致，请重启。")
        return f"/mcp 401，MCP {VERSION} 握手和 {len(tools)} 项工具通过"


def doctor(
    home: Path,
    settings: Installation,
    wait: int = 0,
    require_auto: bool = False,
    *,
    redact: bool = False,
) -> int:
    dep = settings.deployment
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    deadline = time.monotonic() + wait
    print("结果 | 检查项 | 详情")
    print(" OK  | 配置 | JSON、工作区路径与权限校验通过")
    for index, (alias, area) in enumerate(settings.工作区.items(), 1):
        if redact:
            alias = f"工作区 {index}"
        print(
            f" OK  | {alias} | write={area.可写} git_write={area.可提交} git_remote={area.可远端} tasks={len(area.任务)}"
        )
    rows = []
    while True:
        rows = []
        for title, base in (
            ("本机", settings.origin),
            ("公网 HTTPS", "https://" + dep.domain),
        ):
            if title == "公网 HTTPS" and not dep.domain:
                rows.append(("SKIP", title, "仅本机模式"))
                continue
            try:
                rows.append(("OK", title, probe(settings, base)))
            except SetupError as exc:
                rows.append(("FAIL", title, str(exc)))
            except (httpx2.HTTPError, OSError, ValueError, TypeError, KeyError) as exc:
                rows.append(
                    ("FAIL", title, f"{type(exc).__name__}，检查监听、DNS、证书与回源")
                )
        if dep.mode == "manual":
            if running(home, "tunnel"):
                rows.append(("FAIL", "隧道进程", "仍有旧隧道在运行，请先停止"))
            else:
                rows.append(("SKIP", "隧道进程", "自有反代或仅本机"))
        else:
            ok = (
                Path(dep.client).is_file()
                and os.access(dep.client, os.X_OK)
                and running(home, "tunnel")
                and running(home, "client")
            )
            rows.append(
                (
                    "OK" if ok else "FAIL",
                    "隧道进程",
                    dep.mode if ok else "检查客户端或 run tunnel",
                )
            )
        try:
            statuses = autostart.manage(home, dep.mode, "status")
            skip = not require_auto and all(
                state == "Absent" for state in statuses.values()
            )
            for role, state in statuses.items():
                if dep.mode == "manual" and role == "tunnel":
                    rows.append(
                        ("FAIL", "登录自启 tunnel", "仍有旧隧道任务，请重装或卸载自启")
                    )
                    continue
                rows.append(
                    (
                        "SKIP" if skip else "OK" if state == "Running" else "FAIL",
                        "登录自启 " + role,
                        state,
                    )
                )
        except (SetupError, OSError, ValueError, subprocess.SubprocessError):
            rows.append(("FAIL", "登录自启", "状态不可用，请检查用户会话。"))
        if not any(row[0] == "FAIL" for row in rows) or time.monotonic() >= deadline:
            break
        time.sleep(2)
    for status, name, detail in rows:
        print(f"{status:^5} | {name} | {detail}")
    if any(row[0] == "FAIL" for row in rows):
        print("未通过体检，未输出连接地址。请检查 logs 目录，修复后重跑 doctor。")
        return 1
    if dep.domain and redact:
        print("体检通过，已隐藏连接地址。")
    elif dep.domain:
        print(
            "请仅粘贴到 Gemini → Connectors → Custom App，完整地址等同密钥，不要转发或写入日志。"
        )
        print("https://" + dep.domain + dep.path)
        print("建议测试：请列出可用工作区和第一个工作区的顶层目录，不要修改文件。")
    else:
        print("仅本机体检通过。接入 Gemini 需要公网 HTTPS 域名，请重新运行 init 配置。")
    return 0
