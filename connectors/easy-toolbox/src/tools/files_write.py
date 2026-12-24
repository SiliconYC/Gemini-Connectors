# ◑ 导入
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from shared.backup.storage import (
    api_原子写入,
    api_备份目录,
    api_复制,
    api_搬入,
)
from shared.limits.control import api_文本
from shared.path_guard.guard import api_链接

from .workspace import 工具_基类


# ◕ 功能
class EditItem(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str
    old_text: str
    new_text: str
    replace_all: bool = False


class 写入_类(工具_基类):
    """先完成整批预演，再备份和替换。服务内串行处理工作区操作。

    更新日志：
    2026.12.21 - 建立。
    """

    def _预演(
        self,
        arg_项: EditItem,
        arg_草稿: dict[Path, str],
        arg_原文: dict[Path, str],
    ) -> None:
        文件 = self.区.api_变更(arg_项.path)
        if any(
            父 in arg_草稿 or (父.exists() and not 父.is_dir()) for 父 in 文件.parents
        ) or any(文件 in 项.parents for 项 in arg_草稿):
            raise ValueError("文件与父目录冲突")
        if not arg_项.old_text:
            if 文件 in arg_草稿 or 文件.exists():
                raise ValueError("文件已存在，禁止覆盖")
            新文 = arg_项.new_text
        else:
            if 文件 not in arg_草稿:
                arg_原文[文件] = api_文本(文件, self.服务)
                arg_草稿[文件] = arg_原文[文件]
            文本 = arg_草稿[文件]
            次数 = 文本.count(arg_项.old_text)
            if not 次数 or (次数 > 1 and not arg_项.replace_all):
                raise ValueError(
                    f"old_text 匹配 {次数} 处，要求唯一匹配或启用 replace_all"
                )
            # 在分配替换结果前检查放大倍数，避免短片段批量替换耗尽内存。
            增量 = len(arg_项.new_text.encode()) - len(arg_项.old_text.encode())
            if len(文本.encode()) + 次数 * 增量 > self.服务.文件兆数 * 1024 * 1024:
                raise ValueError("替换结果超过文件大小上限")
            新文 = 文本.replace(arg_项.old_text, arg_项.new_text)
        if "\0" in 新文 or len(新文.encode()) > self.服务.文件兆数 * 1024 * 1024:
            raise ValueError("结果为二进制或超过文件大小上限")
        arg_草稿[文件] = 新文

    def batch_edit_files(
        self,
        edits: Annotated[list[EditItem], Field(min_length=1, max_length=50)],
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """按序批量替换并外置备份，空 old_text 仅用于新建。"""
        草稿: dict[Path, str] = {}
        原文: dict[Path, str] = {}
        for 索引, 项 in enumerate(edits):
            try:
                self._预演(项, 草稿, 原文)
            except (OSError, ValueError, RuntimeError) as 错误:
                raise ValueError(f"edits[{索引}] {错误}") from 错误
        结果: dict[str, Any] = {
            "dry_run": dry_run,
            "edits": len(edits),
            "files": [
                {
                    "path": 文件.relative_to(self.根).as_posix(),
                    "created": 文件 not in 原文,
                    "bytes": len(内容.encode()),
                }
                for 文件, 内容 in 草稿.items()
            ],
        }
        if dry_run:
            return 结果
        if 原文:
            目录 = api_备份目录(self.服务.备份, self.别名, "batch_edit_files")
            结果["backup_path"] = str(目录)
            for 文件 in 原文:
                self.区.api_变更(str(文件))
                api_复制(文件, 目录 / 文件.relative_to(self.根))
        已写: list[Path] = []
        新目录: list[Path] = []
        try:
            for 文件, 内容 in 草稿.items():
                self.区.api_变更(str(文件))
                if 文件 in 原文:
                    if api_文本(文件, self.服务) != 原文[文件]:
                        raise ValueError("文件在预演后发生变化")
                elif 文件.exists():
                    raise FileExistsError("新文件已被占用")
                for 父 in reversed(文件.relative_to(self.根).parents):
                    路径 = self.根 / 父
                    if not 路径.exists():
                        路径.mkdir()
                        新目录.append(路径)
                api_原子写入(文件, 内容.encode())
                已写.append(文件)
        except (OSError, ValueError, RuntimeError):
            for 文件 in reversed(已写):
                if 文件 in 原文:
                    api_原子写入(文件, 原文[文件].encode())
                else:
                    文件.unlink()
            for 路径 in reversed(新目录):
                路径.rmdir()
            raise
        return 结果

    def move_path(
        self,
        old_path: str,
        new_path: str,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """移动文件或目录，不覆盖已有目标。"""
        源 = self.区.api_变更(old_path, True)
        目标 = self.区.api_变更(new_path, True)
        if not (源.is_file() or 源.is_dir()) or not 目标.parent.is_dir():
            raise ValueError("源或目标父目录不存在")
        if 目标.exists() or 目标.is_relative_to(源):
            raise ValueError("不允许覆盖或移入自身")
        if 源.is_dir():
            for 项 in 源.rglob("*"):
                self.区.api_变更(str(项))
        if not dry_run:
            源.rename(目标)
        return {"old_path": old_path, "new_path": new_path, "dry_run": dry_run}

    @staticmethod
    def _计数(arg_目录: Path) -> int:
        数量 = 0
        待查 = [arg_目录]
        while 待查:
            for 项 in 待查.pop().iterdir():
                if not api_链接(项) and 项.is_dir():
                    待查.append(项)
                else:
                    数量 += 1
        return 数量

    def _删除(
        self,
        arg_路径: str,
        arg_目录: bool,
        arg_预览: bool,
    ) -> dict[str, Any]:
        源 = self.区.api_变更(arg_路径, arg_目录)
        if not (源.is_dir() if arg_目录 else 源.is_file()):
            raise ValueError("删除对象不存在或类型不匹配")
        数量 = self._计数(源) if arg_目录 else 1
        目录 = api_备份目录(
            self.服务.备份,
            self.别名,
            "delete_folder" if arg_目录 else "delete_file",
            arg_预览,
        )
        目标 = 目录 / 源.relative_to(self.根)
        if not arg_预览:
            api_搬入(源, 目标)
        return {
            "path": arg_路径,
            "dry_run": arg_预览,
            "backup_path": str(目标),
            "file_count": 数量,
        }

    def delete_file(self, path: str, dry_run: bool = False) -> dict[str, Any]:
        """将单个文件移入外置备份并返回路径。"""
        return self._删除(path, False, dry_run)

    def delete_folder(self, path: str, dry_run: bool = False) -> dict[str, Any]:
        """将整个目录移入外置备份，支持预览。"""
        return self._删除(path, True, dry_run)
