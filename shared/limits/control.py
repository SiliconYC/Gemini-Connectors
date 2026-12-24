# ◑ 导入
import os
import signal
import subprocess
import tempfile
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from ..config.settings import 服务_类


# ◕ 功能
def api_截断(arg_文本: str, arg_上限: int) -> str:
    return api_输出前缀(arg_文本, len(arg_文本), arg_上限)


def api_输出前缀(
    arg_文本: str,
    arg_总长: int,
    arg_上限: int,
) -> str:
    if arg_总长 <= arg_上限:
        return arg_文本
    标记 = f"\n[truncated: total {arg_总长} chars]"
    return arg_文本[: max(0, arg_上限 - len(标记))] + 标记


def _读取流(arg_描述符: int, arg_上限: int | None) -> str:
    with open(
        arg_描述符, encoding="utf-8", errors="replace", newline="", closefd=False
    ) as 文本流:
        文本流.seek(0)
        if arg_上限 is None:
            return 文本流.read()
        前缀 = 文本流.read(arg_上限)
        总长 = len(前缀)
        while 块 := 文本流.read(65536):
            总长 += len(块)
        return api_输出前缀(前缀, 总长, arg_上限)


def api_文本(arg_文件: "Path", arg_服务: "服务_类") -> str:
    上限 = arg_服务.文件兆数 * 1024 * 1024
    if not arg_文件.is_file():
        raise ValueError("文件不存在或不是普通文件")
    if arg_文件.stat().st_size > 上限:
        raise ValueError("文件超过大小上限")
    with arg_文件.open("rb") as 流:
        数据 = 流.read(上限 + 1)
    if len(数据) > 上限 or b"\0" in 数据:
        raise ValueError("二进制或超限文件")
    return 数据.decode("utf-8")


def api_执行(
    arg_服务: "服务_类",
    arg_目录: "Path",
    arg_命令: list[str],
    arg_秒数: int | None = None,
    arg_环境: dict[str, str] | None = None,
    arg_输出上限: int | None = None,
) -> subprocess.CompletedProcess[str]:
    秒数 = arg_服务.默认秒数 if arg_秒数 is None else arg_秒数
    if not 1 <= 秒数 <= arg_服务.最大秒数:
        raise ValueError("超时时间越界")
    环境 = {
        键: 值
        for 键, 值 in os.environ.items()
        if not 键.startswith(("GIT_", "GEMINI_CONNECTORS_"))
    }
    环境.update(PYTHONUTF8="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    if arg_环境:
        环境.update(arg_环境)
    # 临时流避免超大输出阻塞管道。超时后清理同一进程树。
    with (
        tempfile.TemporaryFile() as 输出,
        tempfile.TemporaryFile() as 错误,
        subprocess.Popen(
            arg_命令,
            cwd=arg_目录,
            env=环境,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=输出,
            stderr=错误,
            encoding="utf-8",
            errors="replace",
            start_new_session=os.name != "nt",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        ) as 进程,
    ):
        try:
            退出码 = 进程.wait(timeout=秒数)
        except subprocess.TimeoutExpired as 超时:
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/T", "/F", "/PID", str(进程.pid)],
                        capture_output=True,
                        timeout=5,
                        check=False,
                    )
                else:
                    os.killpg(进程.pid, signal.SIGKILL)
            finally:
                进程.kill()
            raise TimeoutError(f"执行超时，限制 {秒数} 秒") from 超时
        return subprocess.CompletedProcess(
            arg_命令,
            退出码,
            _读取流(输出.fileno(), arg_输出上限),
            _读取流(错误.fileno(), arg_输出上限),
        )
