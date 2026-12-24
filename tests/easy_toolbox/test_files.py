# ◑ 导入
import os
import subprocess
import sys
from pathlib import Path

import pytest
from src.tools.files_read import 读取_类
from src.tools.files_write import EditItem, 写入_类
from src.tools.tasks import 任务工具_类

from shared.config.settings import 任务_类, 配置_类


# ◕ 功能
def test_搜索超时与截断(配置: 配置_类):
    工具 = 读取_类(配置)
    工具.服务.默认秒数 = 1
    工具.服务.输出字符 = 80
    (工具.根 / "long").write_bytes(b"a" * 300 + b"!")
    with pytest.raises(TimeoutError):
        工具.search("(a+)+$", regex=True)
    文本 = 工具.search("a")
    assert len(文本) == 80 and 文本.endswith("[truncated: total 309 chars]")
    with pytest.raises(ValueError, match="大小上限"):
        写入_类(配置).batch_edit_files(
            [EditItem(path="long", old_text="a", new_text="x" * 8000, replace_all=True)]
        )
    assert not 工具.服务.备份.exists()


def test_目录上限(配置: 配置_类):
    工具 = 读取_类(配置)
    for 序号 in range(401):
        (工具.根 / f"{序号}.txt").touch()
    树 = 工具.list_dir().splitlines()
    assert len(树) == 401 and 树[-1] == "[truncated: 400 entries]"


def test_读与搜索(配置: 配置_类):
    工具 = 读取_类(配置)
    根 = 工具.根
    for 目录 in ("src", "node_modules", ".hidden"):
        (根 / 目录).mkdir()
        (根 / 目录 / "file.py").write_bytes(b"one\nTwo\nthree\n")
    (根 / "src/b.md").write_bytes(b"TWO")
    (根 / ".env").write_bytes(b"two")
    for 名, 数据 in [
        ("bin", b"two\0"),
        ("invalid", b"\xff"),
        ("big", b"x" * (2**21 + 1)),
    ]:
        (根 / 名).write_bytes(数据)
        with pytest.raises(ValueError):
            工具.read_file(名)
    assert ".hidden" not in 工具.list_dir() and "file.py" not in 工具.list_dir(depth=1)
    assert "node_modules" not in 工具.list_dir(include_hidden=True)
    assert 工具.search("two", "src", glob="*.py,*.md").splitlines() == [
        "src/b.md:1: TWO",
        "src/file.py:2: Two",
    ]
    assert not 工具.search("two", regex=True)
    assert "src/file.py:1: one" in 工具.search(
        "T.o", "src", regex=True, context_lines=1
    )
    assert len(工具.search("two", regex=True, ignore_case=True).splitlines()) == 3
    工具.服务.读取字节 = 8
    assert "next start_line=2" in 工具.read_file("src/file.py")
    assert "2: Two" in 工具.read_file("src/file.py", 2, 2)
    with pytest.raises(PermissionError):
        工具.read_file(".env")


def test_批量(配置: 配置_类):
    工具 = 写入_类(配置)
    文件 = 工具.根 / "a"
    文件.write_bytes(b"a a")
    首项 = EditItem(path="a", old_text="a", new_text="b", replace_all=True)
    新建 = EditItem(path="sub/x", old_text="", new_text="c")
    for 项 in (
        EditItem(path="a", old_text="b", new_text="c"),
        EditItem(path="a", old_text="", new_text="c"),
        EditItem(path="a", old_text="z", new_text="c"),
        EditItem(path=".env", old_text="", new_text="c"),
        EditItem(path="../a", old_text="", new_text="c"),
    ):
        with pytest.raises(ValueError, match=r"edits\[1\]"):
            工具.batch_edit_files([首项, 项])
        assert 文件.read_bytes() == b"a a"
    批次 = [首项, EditItem(path="a", old_text="b b", new_text="end"), 新建]
    工具.batch_edit_files(批次, True)
    assert not (工具.根 / "sub").exists() and not 工具.服务.备份.exists()
    结果 = 工具.batch_edit_files(批次)
    备份 = Path(结果["backup_path"])
    assert (
        备份.parent == 工具.服务.备份 / "main" and (备份 / "a").read_bytes() == b"a a"
    )
    assert 文件.read_bytes() == b"end" and (工具.根 / "sub/x").read_bytes() == b"c"
    工具.区.可写 = False
    with pytest.raises(ValueError, match="只读"):
        工具.batch_edit_files([首项])
    with pytest.raises(PermissionError):
        工具.delete_file("a")


def test_落盘失败回滚(配置: 配置_类, monkeypatch: pytest.MonkeyPatch):
    工具 = 写入_类(配置)
    (工具.根 / "a").write_bytes(b"old")
    原替换 = os.replace

    def 替换(arg_源: Path, arg_目标: Path):
        if arg_目标.name == "b":
            raise OSError("模拟写入失败")
        原替换(arg_源, arg_目标)

    monkeypatch.setattr(os, "replace", 替换)
    with pytest.raises(OSError, match="模拟"):
        工具.batch_edit_files(
            [
                EditItem(path="a", old_text="old", new_text="new"),
                EditItem(path="sub/b", old_text="", new_text="new"),
            ]
        )
    assert (工具.根 / "a").read_bytes() == b"old" and not (工具.根 / "sub").exists()


def test_移动删除(配置: 配置_类, tmp_path: Path):
    工具 = 写入_类(配置)
    根 = 工具.根
    (根 / "src").mkdir()
    (根 / "src/a").write_bytes(b"first")
    (根 / "src/b").touch()
    for 源, 目标 in [
        ("src", "src/sub"),
        ("src/a", "src/b"),
        (".", "x"),
        ("src/a", "safe/keep"),
    ]:
        with pytest.raises((ValueError, PermissionError)):
            工具.move_path(源, 目标)
    工具.move_path("src/a", "src/file", True)
    assert (根 / "src/a").exists()
    工具.move_path("src/a", "src/file")
    工具.delete_file("src/file", True)
    assert not 工具.服务.备份.exists()
    备份 = Path(工具.delete_file("src/file")["backup_path"])
    assert 备份.read_bytes() == b"first" and not (根 / "src/file").exists()
    备份.rename(根 / "src/file")
    (根 / "src/.env").touch()
    预览 = 工具.delete_folder("src", True)
    assert 预览["file_count"] == 3 and not Path(预览["backup_path"]).exists()
    目录 = Path(工具.delete_folder("src")["backup_path"])
    assert not (根 / "src").exists() and (目录 / ".env").exists()
    目录.rename(根 / "src")
    assert (根 / "src/file").read_bytes() == b"first"
    链接 = 根 / "link"
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(链接), str(根 / "src")], check=True
        )
    else:
        链接.symlink_to(根 / "src")
    for 名 in [".", "safe", "link"]:
        with pytest.raises(PermissionError):
            工具.delete_folder(名)
    with pytest.raises(PermissionError):
        工具.delete_file("link")
    with pytest.raises(PermissionError):
        工具.move_path("link", "other")


def test_任务(配置: 配置_类):
    工具 = 任务工具_类(配置)
    工具.服务.输出字符 = 80
    for 名, 源码 in [
        (
            "out",
            "import os,sys;print(os.environ['PYTHONUTF8']+'x'*200);print('err',file=sys.stderr)",
        ),
        ("slow", "import time;time.sleep(5)"),
    ]:
        工具.区.任务[名] = 任务_类.model_validate(
            {"command": sys.executable, "args": ["-c", 源码]}
        )
    结果 = 工具.run_task("out")
    assert 结果["exit_code"] == 0 and str(结果["stdout"]).startswith("1")
    assert "[truncated: total" in str(结果["stdout"]) and "err" in str(结果["stderr"])
    with pytest.raises(PermissionError):
        工具.run_task("unknown")
    with pytest.raises(ValueError):
        工具.run_task("slow", 301)
    with pytest.raises(TimeoutError):
        工具.run_task("slow", 1)
