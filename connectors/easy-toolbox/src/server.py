# ◑ 导入
import argparse
from typing import TYPE_CHECKING

import uvicorn
from mcp.server.transport_security import TransportSecuritySettings

from shared.auth.security import 鉴权_类
from shared.config.settings import api_加载, api_配置路径

from .registry import 注册表_类

if TYPE_CHECKING:
    from shared.config.settings import 配置_类


# ◕ 功能
def api_应用(arg_配置: "配置_类") -> 鉴权_类:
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
    return 鉴权_类(应用, 服务.令牌, 服务.来源)


def api_启动() -> None:
    解析 = argparse.ArgumentParser(description="启动 easy-toolbox")
    选择 = 解析.add_mutually_exclusive_group()
    选择.add_argument("--config")
    选择.add_argument("--profile")
    解析.add_argument("--host")
    解析.add_argument("--port", type=int)
    解析.add_argument("--allow-non-loopback", action="store_true")
    解析.add_argument("--check-only", action="store_true")
    参数 = 解析.parse_args()
    配置 = api_加载(
        api_配置路径(参数.config, 参数.profile),
        参数.host,
        参数.port,
        参数.allow_non_loopback,
    )
    应用 = api_应用(配置)
    服务 = 配置.服务
    主机 = f"[{服务.主机}]" if ":" in 服务.主机 else 服务.主机
    print(f"[信息] 监听地址 http://{主机}:{服务.端口}/mcp")
    if not 服务.令牌:
        print("[警告] 未启用 Bearer 鉴权，请勿直接开放公网入口。")
    for 别名, 区 in 配置.工作区.items():
        print(
            f"[信息] {别名} write={区.可写} git_write={区.可提交} git_remote={区.可远端} tasks={len(区.任务)}"
        )
    if 参数.check_only:
        print("[完成] 自检通过")
        return
    uvicorn.run(
        应用, host=服务.主机, port=服务.端口, proxy_headers=False, access_log=False
    )
