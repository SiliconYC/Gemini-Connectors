# ◑ 导入
import errno
import os
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from ..path_guard.guard import api_敏感, api_链接


# ◕ 功能
def api_原子写入(arg_文件: Path, arg_内容: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=arg_文件.parent, delete=False) as 流:
        临时 = Path(流.name)
        try:
            流.write(arg_内容)
            流.close()
            if arg_文件.exists():
                shutil.copymode(arg_文件, 临时)
            os.replace(临时, arg_文件)
        finally:
            流.close()
            临时.unlink(missing_ok=True)


def api_备份目录(
    arg_根: Path,
    arg_别名: str,
    arg_操作: str,
    arg_预览: bool = False,
) -> Path:
    目录 = arg_根 / arg_别名
    if 目录.resolve() != 目录 or api_链接(目录):
        raise PermissionError("备份目录发生重定向")
    时间 = datetime.now()
    while True:
        路径 = 目录 / f"{时间:%Y%m%d-%H%M%S}-{时间.microsecond // 1000:03}_{arg_操作}"
        if arg_预览:
            return 路径
        try:
            路径.mkdir(mode=0o700, parents=True)
            return 路径
        except FileExistsError:
            if not 目录.is_dir():
                raise
            时间 += timedelta(milliseconds=1)


def api_复制(arg_源: Path, arg_目标: Path) -> None:
    arg_目标.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(arg_源, arg_目标)
    if arg_源.stat().st_size != arg_目标.stat().st_size:
        raise OSError("备份大小不符，保留源文件")


def api_搬入(arg_源: Path, arg_目标: Path) -> None:
    arg_目标.parent.mkdir(parents=True, exist_ok=True)
    try:
        arg_源.rename(arg_目标)
        return
    except OSError as 错误:
        if 错误.errno != errno.EXDEV:
            raise
    if arg_源.is_dir():
        # 跨卷复制必然要读内容。若不能保证敏感项只作原子移动，就保留源目录。
        for 项 in arg_源.rglob("*"):
            if (
                api_敏感(项.name)
                or api_链接(项)
                or not (项.is_dir() or (项.is_file() and 项.stat().st_nlink == 1))
            ):
                raise PermissionError("含敏感项、链接或特殊文件的目录必须同卷备份")
        shutil.copytree(arg_源, arg_目标, symlinks=True)
        for 项 in arg_源.rglob("*"):
            if (
                项.is_file()
                and 项.stat().st_size
                != (arg_目标 / 项.relative_to(arg_源)).stat().st_size
            ):
                raise OSError("目录备份不完整，保留源目录")
        shutil.rmtree(arg_源)
    else:
        api_复制(arg_源, arg_目标)
        arg_源.unlink()
