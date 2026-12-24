# ◑ 导入
import subprocess
from pathlib import Path

import pytest
from src.tools.git import 版本工具_类, 版本错误_类

from shared.config.settings import 配置_类


# ◕ 功能
def _运行(arg_根: Path, *arg_参数: str) -> str:
    return subprocess.run(
        ["git", *arg_参数],
        cwd=arg_根,
        check=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=15,
    ).stdout.strip()


def _身份(arg_根: Path):
    for 键, 值 in [
        ("user.name", "Test"),
        ("user.email", "test@example.invalid"),
        ("commit.gpgSign", "false"),
        ("core.hooksPath", str(arg_根 / ".git/hooks")),
        ("core.autocrlf", "false"),
    ]:
        _运行(arg_根, "config", 键, 值)


@pytest.fixture
def 仓库(配置: 配置_类, tmp_path: Path) -> 版本工具_类:
    工具 = 版本工具_类(配置)
    根 = 工具.根
    _运行(根, "init", "-b", "main")
    _身份(根)
    for 名 in ("a", "b", "c", ".env"):
        (根 / 名).write_bytes(b"base\n")
    _运行(根, "add", "-f", "--", "a", "b", "c", ".env")
    _运行(根, "commit", "-m", "base")
    return 工具


def test_提交与恢复(仓库: 版本工具_类):
    根 = 仓库.根
    (根 / "a").write_bytes(b"edited\n")
    (根 / "b").write_bytes(b"staged\n")
    (根 / "c").write_bytes(b"dirty\n")
    (根 / ".env").write_bytes(b"invisible\n")
    _运行(根, "add", "b")
    assert "+edited" in 仓库.git_diff() and "invisible" not in 仓库.git_diff()
    assert "+staged" in 仓库.git_diff(staged=True)
    for 项 in ("", ".", "*.txt", ".env", ".git/config", "safe/keep", "missing"):
        with pytest.raises((ValueError, PermissionError)):
            仓库.git_commit([项], "test")
    with pytest.raises(ValueError):
        仓库.git_commit(["a"], "  ")
    索引 = 根 / ".git/index"
    原始 = 索引.read_bytes()
    旧提交 = _运行(根, "rev-parse", "HEAD")
    assert "a" in 仓库.git_commit(["a"], "test", True)["diff_stat"]
    assert 原始 == 索引.read_bytes()
    钩子 = 根 / ".git/hooks/pre-commit"
    钩子.write_bytes(b"#!/bin/sh\necho blocked >&2\nexit 1\n")
    钩子.chmod(0o755)
    with pytest.raises(版本错误_类, match="blocked"):
        仓库.git_commit(["a"], "test")
    assert 原始 == 索引.read_bytes()
    assert _运行(根, "rev-parse", "HEAD") == 旧提交
    钩子.unlink()
    仓库.git_commit(["a"], "test")
    assert _运行(根, "show", "--name-only", "--format=", "HEAD") == "a"
    assert _运行(根, "diff", "--cached", "--name-only") == "b"
    assert (根 / "c").read_bytes() == b"dirty\n"
    (根 / "a").unlink()
    仓库.git_commit(["a"], "remove")
    assert _运行(根, "show", "--name-status", "--format=", "HEAD") == "D\ta"
    assert _运行(根, "diff", "--cached", "--name-only") == "b"


def test_已暂存删除(仓库: 版本工具_类):
    _运行(仓库.根, "rm", "a")
    仓库.git_commit(["a"], "remove")
    assert _运行(仓库.根, "show", "--name-status", "--format=", "HEAD") == "D\ta"


def test_远端(仓库: 版本工具_类, tmp_path: Path):
    根 = 仓库.根
    远端 = tmp_path / "origin.git"
    _运行(tmp_path, "init", "--bare", "-b", "main", str(远端))
    _运行(根, "remote", "add", "local", str(远端))
    _运行(根, "push", "-u", "local", "main")
    with pytest.raises(PermissionError):
        仓库.git_pull()
    仓库.区.可远端 = True
    with pytest.raises(PermissionError, match="保护"):
        仓库.git_push()
    _运行(根, "switch", "-c", "topic")
    with pytest.raises(版本错误_类, match="upstream"):
        仓库.git_pull()
    _运行(根, "push", "-u", "local", "topic")
    (根 / "a").write_bytes(b"local")
    with pytest.raises(版本错误_类, match="变更"):
        仓库.git_pull()
    仓库.git_commit(["a"], "local")
    旧提交 = _运行(远端, "rev-parse", "topic")
    仓库.git_push(True)
    assert _运行(远端, "rev-parse", "topic") == 旧提交
    仓库.git_push()
    assert _运行(远端, "rev-parse", "topic") == _运行(根, "rev-parse", "HEAD")
    对端 = tmp_path / "peer"
    _运行(tmp_path, "clone", "-b", "topic", str(远端), str(对端))
    _身份(对端)
    (对端 / "b").write_bytes(b"peer")
    _运行(对端, "commit", "-am", "remote")
    _运行(对端, "push", "origin", "topic")
    assert 仓库.git_pull(dry_run=True)["behind"] == 1
    assert (根 / "b").read_bytes() == b"base\n"
    仓库.git_pull()
    assert (根 / "b").read_bytes() == b"peer"
    (根 / "a").write_bytes(b"left")
    仓库.git_commit(["a"], "left")
    (对端 / "a").write_bytes(b"right")
    _运行(对端, "commit", "-am", "right")
    _运行(对端, "push", "origin", "topic")
    with pytest.raises(版本错误_类) as 错误:
        仓库.git_push()
    assert 错误.value.代码 == "NON_FAST_FORWARD"
    原始 = _运行(根, "rev-parse", "HEAD")
    for 模式 in ("ff-only", "merge", "rebase"):
        with pytest.raises(版本错误_类):
            仓库.git_pull(模式)
        assert 原始 == _运行(根, "rev-parse", "HEAD")
        assert not _运行(根, "status", "--porcelain")
        assert (根 / "a").read_bytes() == b"left"
    锁 = 根 / ".git/index.lock"
    锁.touch()
    with pytest.raises(版本错误_类, match="index.lock"):
        仓库.git_pull()
    锁.unlink()
    _运行(根, "switch", "--detach")
    with pytest.raises(版本错误_类, match="detached"):
        仓库.git_pull()
