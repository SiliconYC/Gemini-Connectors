# ◑ 导入
import asyncio
import inspect
import json
import logging
from collections.abc import Callable
from threading import Lock
from typing import TYPE_CHECKING, Any

from mcp import types
from mcp.server.lowlevel import Server
from pydantic import BaseModel, ConfigDict, create_model

from shared.limits.control import api_截断
from shared.version import VERSION

from .tools.files_read import 读取_类
from .tools.files_write import 写入_类
from .tools.git import 版本工具_类, 版本错误_类
from .tools.tasks import 任务工具_类
from .tools.workspace import api_信息

if TYPE_CHECKING:
    from mcp.server.context import ServerRequestContext

    from shared.config.settings import 配置_类


# ◕ 功能
class 注册表_类:
    """以同一份签名生成 wire Schema 并严格验证工具入参。

    更新日志：
    2026.12.21 - 建立。
    """

    def __init__(self, arg_配置: "配置_类"):
        self.配置 = arg_配置
        self.互斥 = Lock()
        self.工具: list[types.Tool] = []
        self.模型: dict[str, type[BaseModel]] = {}
        self.处理: dict[str, Callable[..., Any]] = {}
        self._注册("get_workspace_info", api_信息, True)
        for 方法 in (
            读取_类.list_dir,
            读取_类.read_file,
            读取_类.search,
            版本工具_类.git_diff,
        ):
            self._注册(方法.__name__, 方法, True)
        for 方法 in (
            写入_类.batch_edit_files,
            写入_类.move_path,
            写入_类.delete_file,
            写入_类.delete_folder,
            版本工具_类.git_commit,
        ):
            self._注册(方法.__name__, 方法, False)
        if any(区.可远端 for 区 in arg_配置.工作区.values()):
            for 方法 in (版本工具_类.git_pull, 版本工具_类.git_push):
                self._注册(方法.__name__, 方法, False, True)
        if any(区.任务 for 区 in arg_配置.工作区.values()):
            self._注册("run_task", 任务工具_类.run_task, False)

    def _注册(
        self,
        arg_名: str,
        arg_函数: Callable[..., Any],
        arg_只读: bool,
        arg_远端: bool = False,
    ) -> None:
        字段: dict[str, Any] = {"workspace": (str | None, None)}
        if arg_函数 is not api_信息:
            for 名, 参数 in inspect.signature(arg_函数).parameters.items():
                if 名 != "self":
                    字段[名] = (
                        参数.annotation,
                        ...
                        if 参数.default is inspect.Parameter.empty
                        else 参数.default,
                    )
        模型 = create_model(
            arg_名,
            __config__=ConfigDict(
                strict=True, extra="forbid", hide_input_in_errors=True
            ),
            **字段,
        )
        self.模型[arg_名] = 模型
        self.处理[arg_名] = arg_函数
        self.工具.append(
            types.Tool.model_validate(
                {
                    "name": arg_名,
                    "description": inspect.getdoc(arg_函数)
                    or "查看工作区权限、任务和 Git 状态。",
                    "inputSchema": 模型.model_json_schema(),
                    "annotations": {
                        "readOnlyHint": arg_只读,
                        "destructiveHint": not arg_只读,
                        "idempotentHint": arg_只读,
                        "openWorldHint": arg_远端,
                    },
                }
            )
        )

    async def api_列表(
        self,
        arg_上下文: "ServerRequestContext[dict[str,Any]]",
        arg_参数: types.PaginatedRequestParams | None,
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=self.工具)

    def _调用(self, arg_请求: types.CallToolRequestParams) -> str | dict[str, Any]:
        名 = arg_请求.name
        if 名 not in self.处理:
            raise PermissionError("工具未启用")
        参数 = dict(self.模型[名].model_validate(arg_请求.arguments or {}))
        别名 = 参数.pop("workspace")
        函数 = self.处理[名]
        with self.互斥:
            if 函数 is api_信息:
                return api_信息(self.配置, 别名)
            # 只使用注册时记录的函数，外部名称不能用于反射查找。
            for 类型 in (读取_类, 写入_类, 版本工具_类, 任务工具_类):
                if 函数 in vars(类型).values():
                    return 函数(类型(self.配置, 别名), **参数)
        raise RuntimeError("工具未绑定")

    async def api_调用(
        self,
        arg_上下文: "ServerRequestContext[dict[str,Any]]",
        arg_请求: types.CallToolRequestParams,
    ) -> types.CallToolResult:
        失败 = False
        try:
            结果 = await asyncio.to_thread(self._调用, arg_请求)
        except Exception as 错误:  # noqa: BLE001 - MCP 请求边界必须把单次错误转成协议结果
            失败 = True
            代码 = 错误.代码 if isinstance(错误, 版本错误_类) else type(错误).__name__
            结果 = {"code": 代码, "message": str(错误)}
            logging.getLogger(__name__).error(
                "[错误] %r %s %s", arg_请求.name, 代码, 错误
            )
        文本 = 结果 if isinstance(结果, str) else json.dumps(结果, ensure_ascii=False)
        上限 = self.配置.服务.输出字符
        return types.CallToolResult.model_validate(
            {
                "content": [{"type": "text", "text": api_截断(文本, 上限)}],
                "structuredContent": 结果
                if isinstance(结果, dict)
                and (
                    len(文本) <= 上限
                    or ("exit_code" in 结果 and arg_请求.name == "run_task")
                )
                else None,
                "isError": 失败,
            }
        )

    def api_服务(self) -> Server[dict[str, Any]]:
        return Server(
            "easy-toolbox",
            version=VERSION,
            on_list_tools=self.api_列表,
            on_call_tool=self.api_调用,
        )
