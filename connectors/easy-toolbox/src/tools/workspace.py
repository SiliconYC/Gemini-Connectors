# ◑ 导入
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from shared.config.settings import 配置_类


# ◕ 功能
class 工具_基类:
    """为单次请求绑定经预检的工作区。

    更新日志：
    2026.12.21 - 建立。
    """

    def __init__(self, arg_配置: "配置_类", arg_别名: str | None = None):
        self.配置 = arg_配置
        self.服务 = arg_配置.服务
        self.别名 = arg_配置.默认 if arg_别名 is None else arg_别名
        if self.别名 not in arg_配置.工作区:
            raise ValueError("工作区不存在")
        self.区 = arg_配置.工作区[self.别名]
        self.根 = self.区.api_定位(".")


def api_信息(arg_配置: "配置_类", arg_别名: str | None) -> dict[str, Any]:
    from .git import 版本工具_类

    def 摘要(arg_名称: str) -> dict[str, Any]:
        工具 = 版本工具_类(arg_配置, arg_名称)
        区 = 工具.区
        return {
            "workspace": arg_名称,
            **工具.api_状态(),
            "write": 区.可写,
            "git_write": 区.可提交,
            "git_remote": 区.可远端,
            "tasks": sorted(区.任务),
        }

    if arg_别名 is not None:
        return 摘要(arg_别名)
    return {
        "default_workspace": arg_配置.默认,
        "workspaces": [摘要(名) for 名 in arg_配置.工作区],
    }
