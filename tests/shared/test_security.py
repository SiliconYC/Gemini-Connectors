# ◑ 导入
import errno
import os
import stat
import subprocess
from pathlib import Path

import pytest
from starlette.datastructures import Headers
from starlette.responses import Response

from shared.auth.security import 鉴权_类
from shared.backup.storage import api_搬入
from shared.config.settings import api_加载, api_配置路径, 配置_类
from shared.path_guard.guard import api_检查根, api_路径


# ◕ 功能
@pytest.mark.parametrize(
    "arg_路径",
    [
        "",
        " ",
        "\0",
        "../a",
        "a/../../a",
        r"..\a",
        "D:relative",
        r"Z:\other\out",
        "a:stream",
        r"\\host\share",
        "NUL",
        ".Git/config",
        ".env",
        ".ENV.sample",
        ".env.example",
        ".env.template",
        "x.pem",
        "A.Key",
        "a.p12",
        "a.PFX",
        "id_rsa.pub",
        "id_ed25519",
        "id_ed25519.pub",
        "credentials.JSON",
        "mySecret.dat",
        ".git.",
    ],
    ids=map(str, range(26)),
)
def test_路径(配置: 配置_类, arg_路径: str):
    with pytest.raises((ValueError, PermissionError)):
        配置.工作区["main"].api_定位(arg_路径)


def test_文件符号链接(配置: 配置_类, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    区 = 配置.工作区["main"]
    外部 = tmp_path / "outside"
    外部.write_bytes(b"not shared")
    链接 = 区.根 / "link.txt"
    try:
        链接.symlink_to(外部)
    except OSError as 错误:
        if os.name != "nt" or 错误.winerror != 1314:
            raise
        # 无符号链接创建权限的 Windows 仅在此处模拟 lstat。目录联接另作实测。
        原状态 = Path.lstat

        def 状态(arg_文件: Path) -> os.stat_result:
            if arg_文件 == 链接:
                return os.stat_result((stat.S_IFLNK, 0, 0, 1, 0, 0, 0, 0, 0, 0))
            return 原状态(arg_文件)

        monkeypatch.setattr(Path, "lstat", 状态)
    for 定位 in (区.api_定位, 区.api_变更):
        with pytest.raises(PermissionError, match="链接"):
            定位("link.txt")
    assert 外部.read_bytes() == b"not shared"


def test_绝对路径与链接(配置: 配置_类, tmp_path: Path):
    区 = 配置.工作区["main"]
    assert 区.api_定位(r"a\b") == 区.api_定位(str(区.根 / "a" / "b"))
    with pytest.raises(PermissionError):
        区.api_定位(str(tmp_path / "other"))
    链接 = 区.根 / "link"
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(链接), str(tmp_path)], check=True
        )
        assert api_路径(区.根, str(区.根).swapcase()) == 区.根
    else:
        链接.symlink_to(tmp_path, target_is_directory=True)
    try:
        for 项 in ("link", "link/missing/new"):
            with pytest.raises(PermissionError):
                区.api_变更(项)
    finally:
        if os.name == "nt":
            链接.rmdir()
        else:
            链接.unlink()


def test_预检(配置: 配置_类, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    for 根 in (
        Path.home(),
        Path(Path.home().anchor),
        Path(os.environ["SystemRoot"]) if os.name == "nt" else Path("/etc"),
    ):
        with pytest.raises(ValueError):
            api_检查根(根, True)
    monkeypatch.setenv("GEMINI_CONNECTORS_HOME", str(tmp_path))
    monkeypatch.setenv("GEMINI_CONNECTORS_CONFIG", str(tmp_path / "env"))
    assert api_配置路径() == tmp_path / "env"
    assert api_配置路径(None, "local") == tmp_path / "profiles" / "local.json"
    文件 = api_配置路径(str(tmp_path / "settings.json"))
    with pytest.raises(ValueError, match="回环"):
        api_加载(文件, "0.0.0.0")
    assert api_加载(文件, "0.0.0.0", 9000, True).服务.端口 == 9000
    with pytest.raises(ValueError, match="init_config"):
        api_加载(tmp_path / "missing")
    with pytest.raises(ValueError):
        api_配置路径(None, "../x")


@pytest.mark.parametrize(
    "arg_主机",
    [
        "*",
        "*.example.org",
        "example.org:*",
        "example.org:99999",
        "https://example.org",
        "user@example.org",
        "example.org/path",
        "",
    ],
)
def test_主机白名单(配置: 配置_类, tmp_path: Path, arg_主机: str):
    配置.服务.允许主机 = [arg_主机]
    with pytest.raises(ValueError):
        配置.api_预检(tmp_path / "settings.json")


def test_来源与令牌():
    凭据 = os.urandom(8).hex()
    鉴权 = 鉴权_类(Response(), 凭据, ["https://test.example"])
    assert 鉴权.api_校验(Headers()) == 401
    assert 鉴权.api_校验(Headers({"Authorization": "Bearer invalid"})) == 401
    头 = {"Authorization": "Bearer " + 凭据}
    assert 鉴权.api_校验(Headers(头)) == 200
    for 来源 in [
        "https://test.example",
        "http://localhost:8000",
        "http://[::1]",
        "https://127.0.0.1",
    ]:
        assert 鉴权.api_校验(Headers(头 | {"Origin": 来源})) == 200
    for 来源 in [
        "null",
        "http://localhost@other.example",
        "https://test.example.evil",
        "http://localhost:123/path",
        "",
    ]:
        assert 鉴权.api_校验(Headers(头 | {"Origin": 来源})) == 403


def test_跨卷(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def 跨卷(arg_源: Path, arg_目标: Path):
        raise OSError(errno.EXDEV, "跨卷")

    monkeypatch.setattr(Path, "rename", 跨卷)
    目录 = tmp_path / "source"
    目录.mkdir()
    (目录 / ".env").touch()
    with pytest.raises(PermissionError):
        api_搬入(目录, tmp_path / "target")
    (目录 / ".env").unlink()
    (目录 / "file").write_bytes(b"data")
    api_搬入(目录, tmp_path / "target")
    assert not 目录.exists()
    assert (tmp_path / "target/file").read_bytes() == b"data"
