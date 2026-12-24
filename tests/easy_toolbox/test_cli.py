# ◑ 导入
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shared.config.settings import 配置_类
from shared.deploy.config import Installation, load


# ◕ 功能
def test_向导与模板(tmp_path: Path):
    根 = tmp_path / "有 空格"
    根.mkdir()
    for 模板 in (
        "templates/config.example.json",
        "connectors/easy-toolbox/examples/easy-toolbox.example.json",
    ):
        示例 = Installation.model_validate_json(Path(模板).read_bytes())
        assert not 示例.deployment.path_key
        区 = 示例.工作区[示例.默认]
        assert not (区.可写 or 区.可提交 or 区.可远端)
        assert 区.任务["status"].参数 == ["status", "--short"]


def test_脚本(tmp_path: Path):
    根 = tmp_path / "some space"
    根.mkdir()
    home = tmp_path / "home"

    def run(*args: str):
        return subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "scripts/connector.py", *args],
            check=False,
            capture_output=True,
            encoding="utf8",
            timeout=35,
            env=os.environ | {"GEMINI_CONNECTORS_HOME": str(home)},
        )

    assert run("doctor").returncode != 0
    init = ["init", "--non-interactive", "--no-autostart", "--mode", "manual"]
    assert (
        run(*init, "--workspace", "main=" + str(根), "--port", "9876").returncode == 0
    )
    original = (home / "config.json").read_bytes()
    assert run(*init).returncode == 0
    assert (home / "config.json").read_bytes() == original
    result = run(*init, "--write", "main")
    assert result.returncode == 0
    cfg = load(home)
    assert cfg.工作区["main"].可写 and cfg.服务.端口 == 9876
    assert cfg.deployment.path not in result.stdout + result.stderr


def validate(path: Path):
    cfg = 配置_类.model_validate_json(path.read_bytes())
    cfg.api_预检(path)


def test_预检失败(配置: 配置_类, tmp_path: Path):
    文件 = tmp_path / "settings.json"
    原始 = 配置.model_dump(mode="json", by_alias=True)
    for 项 in [
        {"version": True},
        {"server": {"auth_token": "ignored"}},
        {"server": {"host": "0.0.0.0"}},
        {"version": 2},
        {"workspaces": {}},
        {"default_workspace": "bad"},
    ]:
        文件.write_text(json.dumps(原始 | 项), encoding="utf-8")
        with pytest.raises(ValueError):
            validate(文件)
    区 = 原始["workspaces"]["main"]
    for 项 in [
        {"command": "", "args": []},
        {"command": "git", "args": "x"},
        {"command": "git", "args": [], "cwd": "../"},
    ]:
        区["tasks"] = {"test": 项}
        文件.write_text(json.dumps(原始), encoding="utf-8")
        with pytest.raises((ValueError, PermissionError)):
            validate(文件)
