# ◑ 导入
import hmac
import ipaddress
import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse

if TYPE_CHECKING:
    from starlette.types import (
        ASGIApp,
        Receive,
        Scope,
        Send,
    )


# ◕ 功能
def api_回环(arg_主机: str) -> bool:
    if arg_主机.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(arg_主机).is_loopback
    except ValueError:
        return False


def api_来源主机(arg_来源: str) -> str:
    if not re.fullmatch(
        r"https?://(?:[a-z0-9.-]+|\[[a-f0-9:]+\])(?::[0-9]+)?", arg_来源, re.IGNORECASE
    ):
        raise ValueError("来源必须为完整 HTTP(S) Origin")
    解析 = urlsplit(arg_来源)
    if not 解析.hostname or 解析.port == 0:
        raise ValueError("无效来源")
    return 解析.hostname


class 鉴权_类:
    """校验所有 HTTP 请求的凭据与来源。

    更新日志：
    2026.12.21 - 建立。
    """

    def __init__(
        self,
        arg_应用: "ASGIApp",
        arg_令牌: str,
        arg_来源: list[str],
    ):
        self.应用 = arg_应用
        self.凭据 = f"Bearer {arg_令牌}".encode() if arg_令牌 else b""
        self.来源 = {项.lower() for 项 in arg_来源}

    def api_校验(self, arg_请求头: Headers) -> int:
        凭据 = arg_请求头.getlist("authorization")
        if self.凭据 and (
            len(凭据) != 1
            or not hmac.compare_digest(凭据[0].encode("latin1"), self.凭据)
        ):
            return 401
        来源 = arg_请求头.getlist("origin")
        if 来源:
            try:
                主机 = api_来源主机(来源[0])
            except ValueError:
                return 403
            if len(来源) != 1 or not (api_回环(主机) or 来源[0].lower() in self.来源):
                return 403
        return 200

    async def __call__(
        self,
        arg_范围: "Scope",
        arg_接收: "Receive",
        arg_发送: "Send",
    ) -> None:
        if arg_范围["type"] == "http":
            状态 = self.api_校验(Headers(scope=arg_范围))
            if 状态 != 200:
                响应 = PlainTextResponse(
                    "拒绝访问",
                    状态,
                    headers={"WWW-Authenticate": "Bearer"} if 状态 == 401 else {},
                )
                await 响应(arg_范围, arg_接收, arg_发送)
                return
        await self.应用(arg_范围, arg_接收, arg_发送)
