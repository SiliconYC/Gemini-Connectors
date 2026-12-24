# ◑ 导入
import re
import shutil
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field

from shared.backup.storage import api_原子写入
from shared.limits.control import api_执行
from shared.path_guard.guard import api_路径, api_链接

from .workspace import 工具_基类


# ◕ 功能
class 版本错误_类(RuntimeError):
    """为协议错误保留可判别的 Git 状态。

    更新日志：
    2026.12.21 - 建立。
    """

    def __init__(self, arg_消息: str, arg_代码: str = "GIT_ERROR"):
        self.代码 = arg_代码
        super().__init__(arg_消息)


class 版本工具_类(工具_基类):
    """只在工作区根仓库操作，显式限定 pathspec、分支和上游。

    更新日志：
    2026.12.21 - 建立。
    """

    def _执行(self, *arg_参数: str, arg_可空: bool = False) -> str:
        结果 = api_执行(
            self.服务,
            self.根,
            ["git", "--literal-pathspecs", "-c", "core.quotePath=false", *arg_参数],
            arg_环境={"LC_ALL": "C", "LANG": "C"},
        )
        if 结果.returncode:
            if arg_可空 and 结果.returncode == 1:
                return ""
            消息 = (结果.stderr + "\n" + 结果.stdout).strip()
            消息 = re.sub(r"(https?://)[^/\s]+@", r"\1", 消息)
            if "non-fast-forward" in 消息 or "fetch first" in 消息:
                raise 版本错误_类("远端分支领先或已分叉，请先同步", "NON_FAST_FORWARD")
            raise 版本错误_类(消息 or f"Git 退出码 {结果.returncode}")
        return 结果.stdout

    def _仓库(self) -> bool:
        if api_链接(self.根 / ".git"):
            raise PermissionError("拒绝链接形式的 Git 元数据目录")
        return (
            (self.根 / ".git").exists()
            and shutil.which("git") is not None
            and (
                Path(self._执行("rev-parse", "--show-toplevel").strip()).resolve()
                == self.根
            )
        )

    def _分支(self) -> str:
        return self._执行(
            "symbolic-ref", "--quiet", "--short", "HEAD", arg_可空=True
        ).strip()

    def api_状态(self) -> dict[str, Any]:
        存在 = self._仓库()
        return {
            "is_git": 存在,
            "branch": self._分支() or None if 存在 else None,
            "dirty": bool(self._执行("status", "--porcelain")) if 存在 else False,
        }

    def _元数据(self, arg_名称: str) -> Path:
        路径 = self.根 / self._执行("rev-parse", "--git-path", arg_名称).strip()
        if api_链接(路径):
            raise PermissionError("拒绝链接形式的 Git 元数据文件")
        return 路径

    def _检查状态(self) -> str:
        if not self._仓库():
            raise ValueError("工作区不是 Git 仓库或未安装 Git")
        元目录 = self._元数据("index").parent
        for 项 in (
            "index.lock",
            "MERGE_HEAD",
            "rebase-merge",
            "rebase-apply",
            "CHERRY_PICK_HEAD",
            "REVERT_HEAD",
        ):
            if (元目录 / 项).exists():
                raise 版本错误_类(f"存在 {项}，请先处理")
        分支 = self._分支()
        if not 分支:
            raise 版本错误_类("拒绝 detached HEAD")
        return 分支

    def git_diff(
        self,
        path: str | None = None,
        staged: bool = False,
        max_lines: Annotated[int, Field(ge=20, le=2000)] = 300,
    ) -> str:
        """查看工作树或暂存区的 Git 差异。"""
        if not self._仓库():
            raise ValueError("工作区不是 Git 仓库或未安装 Git")
        范围 = (
            [self.区.api_定位(path).relative_to(self.根).as_posix()]
            if path is not None
            else []
        )
        命令 = ["diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color"]
        if staged:
            命令.append("--cached")
        名单 = self._执行(*命令, "--name-only", "-z", "--", *范围)
        安全 = []
        for 项 in 名单.split("\0"):
            if not 项:
                continue
            try:
                文件 = self.区.api_定位(项)
            except PermissionError:
                continue
            if not 文件.is_dir():
                安全.append(项)
        行 = []
        for 起点 in range(0, len(安全), 50):
            行.extend(self._执行(*命令, "--", *安全[起点 : 起点 + 50]).splitlines())
            if len(行) > max_lines:
                return "\n".join(行[:max_lines] + [f"[truncated: {max_lines} lines]"])
        return "\n".join(行)

    def git_commit(
        self,
        files: Annotated[list[str], Field(min_length=1, max_length=50)],
        message: str,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """仅提交指定文件，保留其他暂存项。"""
        if not self.区.可提交:
            raise PermissionError("未启用 git_write")
        if not message.strip():
            raise ValueError("提交消息不能为空")
        分支 = self._检查状态()
        有提交 = bool(
            self._执行("rev-parse", "--verify", "--quiet", "HEAD", arg_可空=True)
        )
        清单 = []
        for 项 in files:
            if any(符 in 项 for 符 in "*?[]"):
                raise ValueError("提交不接受通配符")
            文件 = api_路径(self.根, 项, tuple(self.区.保护路径), arg_变更=True)
            相对 = 文件.relative_to(self.根).as_posix()
            if 文件.is_dir():
                raise ValueError("提交必须指定单个文件")
            索引项 = self._执行("ls-files", "-z", "--", 相对).split("\0")[:-1]
            历史项 = (
                self._执行(
                    "ls-tree", "-r", "--name-only", "-z", "HEAD", "--", 相对
                ).split("\0")[:-1]
                if 有提交
                else []
            )
            if any(名 != 相对 for 名 in 索引项 + 历史项) or not (
                文件.is_file() or 索引项 or 历史项
            ):
                raise ValueError("拒绝目录或不存在的未跟踪文件")
            清单.append(相对)
        结果 = {"branch": 分支, "files": 清单, "dry_run": dry_run}
        if dry_run:
            结果["diff_stat"] = self._执行(
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--stat",
                *(["HEAD"] if 有提交 else []),
                "--",
                *清单,
            )
            结果["untracked"] = self._执行(
                "ls-files", "--others", "--exclude-standard", "-z", "--", *清单
            ).split("\0")[:-1]
            return 结果
        索引 = self._元数据("index")
        原始 = 索引.read_bytes() if 索引.exists() else None
        try:
            # 已暂存的删除项在索引中已不存在，重复 add 会报 pathspec 错误。
            需添加 = [
                项
                for 项 in 清单
                if (self.根 / 项).is_file() or self._执行("ls-files", "-z", "--", 项)
            ]
            if 需添加:
                self._执行("add", "--", *需添加)
            结果["summary"] = self._执行(
                "commit", "-m", message.strip(), "--only", "--", *清单
            ).strip()
        except (版本错误_类, OSError, ValueError):
            if 原始 is None:
                索引.unlink(missing_ok=True)
            else:
                api_原子写入(索引, 原始)
            raise
        结果["commit"] = self._执行("rev-parse", "HEAD").strip()
        return 结果

    def _上游(self) -> tuple[str, str, str]:
        if not self.区.可远端:
            raise PermissionError("未启用 git_remote")
        分支 = self._检查状态()
        信息 = self._执行(
            "for-each-ref",
            "--format=%(upstream:remotename)%00%(upstream:remoteref)",
            f"refs/heads/{分支}",
        ).strip()
        远端, _, 引用 = 信息.partition("\0")
        if (
            not 远端
            or 远端.startswith("-")
            or 远端 == "."
            or not 引用.startswith("refs/heads/")
        ):
            raise 版本错误_类("缺少有效的 upstream 分支")
        return 分支, 远端, 引用

    def git_pull(
        self,
        mode: Literal["ff-only", "merge", "rebase"] = "ff-only",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """从上游拉取，默认仅快进，预览也会 fetch。"""
        分支, 远端, 引用 = self._上游()
        if self._执行("status", "--porcelain", "--untracked-files=no"):
            raise 版本错误_类("存在未提交的跟踪文件变更")
        if dry_run:
            self._执行("fetch", "--no-tags", 远端)
            领先, 落后 = self._执行(
                "rev-list", "--left-right", "--count", "HEAD...@{upstream}"
            ).split()
            return {
                "branch": 分支,
                "ahead": int(领先),
                "behind": int(落后),
                "dry_run": True,
            }
        选项 = {
            "ff-only": ["--no-rebase", "--ff-only"],
            "merge": ["--no-rebase", "--ff"],
            "rebase": ["--rebase"],
        }[mode]
        原始 = self._执行("rev-parse", "HEAD").strip()
        try:
            输出 = self._执行(
                "pull", "--no-tags", "--no-autostash", "--no-edit", *选项, 远端, 引用
            )
        except (版本错误_类, OSError, ValueError):
            if self._元数据("MERGE_HEAD").exists():
                self._执行("merge", "--abort")
            elif (
                self._元数据("rebase-merge").exists()
                or self._元数据("rebase-apply").exists()
            ):
                self._执行("rebase", "--abort")
            if self._执行("rev-parse", "HEAD").strip() != 原始:
                raise 版本错误_类(f"拉取失败且 HEAD 已变化，请检查原提交 {原始}")
            raise
        return {"branch": 分支, "summary": 输出, "dry_run": False}

    def git_push(self, dry_run: bool = False) -> dict[str, Any]:
        """推送 HEAD 到当前上游，禁止强推。"""
        分支, 远端, 引用 = self._上游()
        if (
            分支 in self.区.保护分支
            or 引用.removeprefix("refs/heads/") in self.区.保护分支
        ):
            raise PermissionError("禁止推送到受保护分支")
        输出 = self._执行(
            "-c",
            f"remote.{远端}.mirror=false",
            "push",
            "--porcelain",
            "--no-follow-tags",
            "--recurse-submodules=no",
            *(["--dry-run"] if dry_run else []),
            远端,
            f"HEAD:{引用}",
        )
        return {
            "branch": 分支,
            "dry_run": dry_run,
            "summary": re.sub(r"(https?://)[^/\s]+@", r"\1", 输出),
        }
