# ◑ 导入
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shared.config.settings import api_加载, 配置_类


# ◕ 功能
def test_向导与模板(tmp_path: Path):
    根 = tmp_path / "有 空格"
    根.mkdir()
    文件 = tmp_path / "config.json"
    subprocess.run(
        [sys.executable, "scripts/init_config.py", "--config", str(文件)],
        input=f'lib\n"{根}"\n\n',
        capture_output=True,
        encoding="utf-8",
        timeout=15,
        check=True,
    )
    配置 = api_加载(文件)
    assert 配置.工作区["lib"].根 == 根 and not 配置.工作区["lib"].可写
    for 模板 in (
        "templates/config.example.json",
        "connectors/easy-toolbox/examples/easy-toolbox.example.json",
    ):
        示例 = 配置_类.model_validate_json(Path(模板).read_bytes())
        区 = 示例.工作区[示例.默认]
        assert not (区.可写 or 区.可提交 or 区.可远端 or 示例.服务.令牌)
        assert 区.任务["status"].参数 == ["status", "--short"]


def test_脚本(tmp_path: Path):
    根 = tmp_path / "some space"
    根.mkdir()
    文件 = tmp_path / "config.json"

    def 运行(arg_入口: str, *arg_参数: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                "scripts/" + arg_入口 + ".py",
                "--config",
                str(文件),
                *arg_参数,
            ],
            input="",
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            check=False,
            env=os.environ
            | {"GEMINI_CONNECTORS_HOME": str(tmp_path / "home"), "PYTHONUTF8": "1"},
        )

    assert 运行("run_easy_toolbox", "--check-only").returncode != 0
    assert (
        运行(
            "init_config", "--root", "'" + str(根).replace(" ", "\\ ") + "'"
        ).returncode
        == 0
    )
    原始 = 文件.read_bytes()
    assert 运行("init_config", "--root", str(根), "--write").returncode != 0
    assert 原始 == 文件.read_bytes()
    assert 运行("init_config", "--root", str(根), "--alias", "extra").returncode == 0
    assert 运行("init_config", "--root", str(根), "--write", "--force").returncode == 0
    配置 = api_加载(文件)
    assert 配置.工作区["main"].可写 and not 配置.工作区["extra"].可写
    配置.服务.令牌 = os.urandom(24).hex()
    文件.write_text(配置.model_dump_json(by_alias=True), encoding="utf-8")
    检查 = 运行("run_easy_toolbox", "--check-only", "--port", "9876")
    assert 检查.returncode == 0 and "9876" in 检查.stdout
    assert 配置.服务.令牌 not in 检查.stdout + 检查.stderr


def test_预检失败(配置: 配置_类, tmp_path: Path):
    文件 = tmp_path / "settings.json"
    原始 = 配置.model_dump(mode="json", by_alias=True)
    for 项 in [
        {"version": True},
        {"version": 2},
        {"workspaces": {}},
        {"default_workspace": "bad"},
    ]:
        文件.write_text(json.dumps(原始 | 项), encoding="utf-8")
        with pytest.raises(ValueError):
            api_加载(文件)
    区 = 原始["workspaces"]["main"]
    for 项 in [
        {"command": "", "args": []},
        {"command": "git", "args": "x"},
        {"command": "git", "args": [], "cwd": "../"},
    ]:
        区["tasks"] = {"test": 项}
        文件.write_text(json.dumps(原始), encoding="utf-8")
        with pytest.raises((ValueError, PermissionError)):
            api_加载(文件)
