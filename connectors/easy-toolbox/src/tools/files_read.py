# ◑ 导入
import multiprocessing
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated

from pydantic import Field

from shared.limits.control import api_文本, api_输出前缀
from shared.path_guard.guard import api_敏感, api_链接

from .workspace import 工具_基类

# ◕ 功能
重目录 = {
    "node_modules",
    ".git",
    "dist",
    "build",
    "__pycache__",
    ".venv",
    ".pytest_cache",
    ".mypy_cache",
}


class 读取_类(工具_基类):
    """文本与目录只读操作。

    更新日志：
    2026.12.21 - 建立。
    """

    def _遍历(
        self,
        arg_目录: Path,
        arg_深度: int | None,
        arg_隐藏: bool,
    ) -> Iterator[tuple[int, Path]]:
        栈 = [(0, iter(sorted(arg_目录.iterdir())))]
        while 栈:
            层, 条目 = 栈[-1]
            项 = next(条目, None)
            if 项 is None:
                栈.pop()
                continue
            if (
                项.name.casefold() in 重目录
                or "\\" in 项.name
                or api_敏感(项.name)
                or api_链接(项)
                or (not arg_隐藏 and 项.name.startswith("."))
            ):
                continue
            try:
                项 = self.区.api_定位(str(项))
            except PermissionError:
                continue
            yield 层, 项
            if 项.is_dir() and (arg_深度 is None or 层 + 1 < arg_深度):
                栈.append((层 + 1, iter(sorted(项.iterdir()))))

    def list_dir(
        self,
        path: str = ".",
        depth: Annotated[int, Field(ge=1, le=4)] = 2,
        include_hidden: bool = False,
    ) -> str:
        """列出目录树，最多返回 400 项。"""
        目录 = self.区.api_定位(path)
        if not 目录.is_dir():
            raise ValueError("目录不存在")
        行 = []
        for 层, 项 in self._遍历(目录, depth, include_hidden):
            if len(行) >= 400:
                行.append("[truncated: 400 entries]")
                break
            行.append("  " * 层 + 项.name + ("/" if 项.is_dir() else ""))
        return "\n".join(行)

    def read_file(
        self,
        path: str,
        start_line: Annotated[int, Field(ge=1)] = 1,
        end_line: Annotated[int, Field(ge=1)] | None = None,
    ) -> str:
        """按行读取 UTF-8 文件，行号从 1 起且含两端。"""
        行 = api_文本(self.区.api_定位(path), self.服务).splitlines()
        总数 = len(行)
        if start_line > max(总数, 1) or (
            end_line is not None and end_line < start_line
        ):
            raise ValueError("行号范围无效")
        结果 = [f"total_lines={总数}"]
        字节数 = 0
        字符数 = len(结果[0])
        for 序号 in range(start_line, min(end_line or 总数, 总数) + 1):
            内容 = f"{序号}: {行[序号 - 1]}"
            字节数 += len(内容.encode()) + 1
            字符数 += len(内容) + 1
            if 字节数 > self.服务.读取字节 or 字符数 + 32 > self.服务.输出字符:
                if 序号 == start_line:
                    raise ValueError(f"第 {序号} 行超过单页上限，共 {总数} 行")
                结果.append(f"next start_line={序号}")
                break
            结果.append(内容)
        return "\n".join(结果)

    def search(
        self,
        query: Annotated[str, Field(min_length=1)],
        path: str = ".",
        glob: str | None = None,
        regex: bool = False,
        ignore_case: bool | None = None,
        context_lines: Annotated[int, Field(ge=0, le=3)] = 0,
        max_results: Annotated[int, Field(ge=1, le=200)] = 40,
    ) -> str:
        """搜索文本，默认字面量忽略大小写、正则区分大小写。"""
        入口 = self.区.api_定位(path)
        if not (入口.is_file() or 入口.is_dir()):
            raise ValueError("搜索路径不存在")
        忽略 = not regex if ignore_case is None else ignore_case
        模式 = re.compile(
            query if regex else re.escape(query), re.IGNORECASE if 忽略 else 0
        )
        筛选 = [项.strip() for 项 in glob.split(",")] if glob else []
        if not regex:
            return self._搜索(入口, 模式, 筛选, context_lines, max_results)
        # Python 正则回溯可能长时间持有解释器锁，需要可独立终止的进程。
        环境 = multiprocessing.get_context("spawn")
        接收, 发送 = 环境.Pipe(duplex=False)
        with 接收, 发送:
            进程 = 环境.Process(
                target=self._正则搜索,
                args=(发送.send, 入口, 模式, 筛选, context_lines, max_results),
            )
            进程.start()
            try:
                发送.close()
                if not 接收.poll(self.服务.默认秒数):
                    raise TimeoutError("正则搜索超时")
                成功, 内容 = 接收.recv()
                if not 成功:
                    raise ValueError(内容)
                return 内容
            finally:
                进程.join(0.2)
                if 进程.is_alive():
                    进程.kill()
                    进程.join()
                进程.close()

    def _正则搜索(
        self,
        arg_发送: Callable[[tuple[bool, str]], None],
        arg_入口: Path,
        arg_模式: re.Pattern[str],
        arg_筛选: list[str],
        arg_上下文: int,
        arg_上限: int,
    ) -> None:
        try:
            文本 = self._搜索(arg_入口, arg_模式, arg_筛选, arg_上下文, arg_上限)
        except (ValueError, OSError, RuntimeError) as 错误:
            arg_发送((False, str(错误)))
        else:
            arg_发送((True, 文本))

    def _搜索(
        self,
        arg_入口: Path,
        arg_模式: re.Pattern[str],
        arg_筛选: list[str],
        arg_上下文: int,
        arg_上限: int,
    ) -> str:
        候选 = (
            self._遍历(arg_入口, None, True) if arg_入口.is_dir() else [(0, arg_入口)]
        )
        结果 = []
        命中 = 0
        总长 = 0
        for _, 文件 in 候选:
            相对 = 文件.relative_to(self.根)
            if not 文件.is_file() or (
                arg_筛选 and not any(相对.match(项) for 项 in arg_筛选)
            ):
                continue
            try:
                行 = api_文本(文件, self.服务).splitlines()
            except ValueError:
                continue
            已显示 = -1
            for 索引, 内容 in enumerate(行):
                if not arg_模式.search(内容):
                    continue
                命中 += 1
                for 位置 in range(
                    max(已显示 + 1, 索引 - arg_上下文),
                    min(len(行), 索引 + arg_上下文 + 1),
                ):
                    片段 = f"{相对.as_posix()}:{位置 + 1}: {行[位置]}"
                    if 总长 < self.服务.输出字符:
                        结果.append(片段[: self.服务.输出字符 - 总长])
                    总长 += len(片段) + 1
                    已显示 = 位置
                if 命中 >= arg_上限:
                    return api_输出前缀("\n".join(结果), 总长 - 1, self.服务.输出字符)
        return api_输出前缀("\n".join(结果), max(总长 - 1, 0), self.服务.输出字符)
