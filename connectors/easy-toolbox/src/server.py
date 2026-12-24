# ◑ 导入
from typing import TYPE_CHECKING

from mcp.server.transport_security import TransportSecuritySettings

from shared.auth.security import 来源检查_类

from .registry import 注册表_类

if TYPE_CHECKING:
    from shared.config.settings import 配置_类


# ◕ 功能
def api_应用(arg_配置: "配置_类") -> 来源检查_类:
    服务 = arg_配置.服务
    主机 = ["127.0.0.1", "localhost", "[::1]", 服务.主机]
    # 保留 SDK 的 Host 检查。来源统一由共享中间件核验，避免两套规则冲突。
    安全 = TransportSecuritySettings(
        allowed_hosts=主机 + [项 + ":*" for 项 in 主机] + 服务.允许主机,
        validate_origin=False,
    )
    应用 = (
        注册表_类(arg_配置)
        .api_服务()
        .streamable_http_app(
            stateless_http=True,
            json_response=True,
            host=服务.主机,
            transport_security=安全,
        )
    )
    return 来源检查_类(应用, 服务.来源)
