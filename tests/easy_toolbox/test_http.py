# ◑ 导入
import asyncio
import json
import secrets
import socket

import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from shared.config.settings import 任务_类, 配置_类
from shared.deploy.config import Deployment, Installation, protect
from shared.deploy.runtime import protected_app


# ◕ 功能
@pytest.mark.parametrize("arg_数量", [10, 11, 13])
def test_真实服务(配置: 配置_类, arg_数量: int):
    区 = 配置.工作区["main"]
    (区.根 / "hello.txt").write_bytes(b"hello")
    if arg_数量 == 11:
        配置.服务.允许主机 = ["tools.example.org"]
    if arg_数量 == 13:
        配置.工作区["other"] = 区.model_copy(deep=True)
        区.可远端 = True
    if arg_数量 >= 11:
        区.任务["status"] = 任务_类.model_validate(
            {"command": "git", "args": ["status"]}
        )
    实例 = Installation.model_validate(
        {
            **配置.model_dump(by_alias=True),
            "deployment": Deployment(
                mode="manual",
                path_key=protect(secrets.token_urlsafe(32)),
                credential="",
            ),
        }
    )
    asyncio.run(_服务测试(实例, arg_数量))


async def _服务测试(arg_配置: Installation, arg_数量: int):
    with socket.socket() as 套接字:
        套接字.bind(("127.0.0.1", 0))
        地址 = f"http://127.0.0.1:{套接字.getsockname()[1]}" + arg_配置.deployment.path
        服务 = uvicorn.Server(
            uvicorn.Config(
                protected_app(arg_配置),
                access_log=False,
                log_level="warning",
                ws="none",
            )
        )
        运行 = asyncio.create_task(服务.serve(sockets=[套接字]))
        try:
            async with asyncio.timeout(25):
                while not 服务.started:
                    if 运行.done():
                        await 运行
                        pytest.fail("服务提前停止")
                    await asyncio.sleep(0.02)
                async with httpx2.AsyncClient(trust_env=False) as 会话:
                    assert (
                        await 会话.post(
                            地址.removesuffix(arg_配置.deployment.path) + "/mcp",
                            headers={"Authorization": "Bearer invalid"},
                        )
                    ).status_code == 401
                    for 主机 in [
                        "bad.example",
                        "tools.example.org:8443",
                        "tools.example.org.bad.example",
                    ]:
                        assert (
                            await 会话.post(地址, headers={"Host": 主机}, json={})
                        ).status_code == 421
                    if arg_数量 == 11:
                        会话.headers["Host"] = "tools.example.org"
                    else:
                        assert (
                            await 会话.post(
                                地址, headers={"Host": "tools.example.org"}, json={}
                            )
                        ).status_code == 421
                    assert (
                        await 会话.post(地址, headers={"Origin": "https://bad.example"})
                    ).status_code == 403
                    async with Client(
                        streamable_http_client(地址, http_client=会话)
                    ) as 客户端:
                        await _检查协议(客户端, arg_数量)
        finally:
            服务.should_exit = True
            await asyncio.wait_for(运行, 5)
        assert 运行.done()


async def _检查协议(arg_客户端: Client, arg_数量: int):
    只读 = {"get_workspace_info", "list_dir", "search", "read_file", "git_diff"}
    远端 = {"git_push", "git_pull"}
    预期 = 只读 | {
        "batch_edit_files",
        "delete_folder",
        "delete_file",
        "move_path",
        "git_commit",
    }
    if arg_数量 == 13:
        预期 |= 远端
    if arg_数量 >= 11:
        预期.add("run_task")
    列表 = (await arg_客户端.list_tools()).model_dump(by_alias=True, exclude_none=True)[
        "tools"
    ]
    assert {项["name"] for 项 in 列表} == 预期
    for 项 in 列表:
        名 = 项["name"]
        描述 = 项["description"]
        assert 0 < len(描述) <= 35 and 描述.count("。") == 1
        模式 = json.dumps(项["inputSchema"], ensure_ascii=False)
        assert 名.isascii() and 模式.isascii() and "arg_" not in 模式
        assert "workspace" in 项["inputSchema"]["properties"]
        assert 项["annotations"] == {
            "readOnlyHint": 名 in 只读,
            "destructiveHint": 名 not in 只读,
            "idempotentHint": 名 in 只读,
            "openWorldHint": 名 in 远端,
        }
    if arg_数量 == 13:
        for 名, 额外 in [("git_push", {}), ("run_task", {"task": "status"})]:
            assert (
                await arg_客户端.call_tool(名, {"workspace": "other", **额外})
            ).is_error
        assert (
            await arg_客户端.call_tool(
                "run_task", {"task": "status", "command": "extra"}
            )
        ).is_error
    信息 = await arg_客户端.call_tool("get_workspace_info", {})
    assert not 信息.is_error and 信息.structured_content["default_workspace"] == "main"
    for 名, 参数 in [
        ("read_file", {"path": "../outside"}),
        ("list_dir", {"depth": 5}),
        ("list_dir", {"depth": True}),
    ]:
        assert (await arg_客户端.call_tool(名, 参数)).is_error
    assert not (await arg_客户端.call_tool("list_dir")).is_error
    编辑 = await arg_客户端.call_tool(
        "batch_edit_files",
        {"edits": [{"path": "hello.txt", "old_text": "hello", "new_text": "world"}]},
    )
    assert not 编辑.is_error
    读取 = await arg_客户端.call_tool("read_file", {"path": "hello.txt"})
    assert not 读取.is_error and "1: world" in 读取.model_dump_json(by_alias=True)
    搜索 = await arg_客户端.call_tool("search", {"query": "w.rld", "regex": True})
    assert not 搜索.is_error and "hello.txt:1: world" in 搜索.model_dump_json()
