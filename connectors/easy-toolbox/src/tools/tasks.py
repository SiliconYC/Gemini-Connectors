# ◑ 导入
import time
from typing import Annotated

from pydantic import Field

from shared.limits.control import api_执行

from .workspace import 工具_基类


# ◕ 功能
class 任务工具_类(工具_基类):
    """只执行本机明确授权的任务。

    更新日志：
    2026.12.21 - 建立。
    """

    def run_task(
        self, task: str, timeout_sec: Annotated[int, Field(ge=1)] | None = None
    ) -> dict[str, int | str | float]:
        """按名称运行白名单任务，参数固定。"""
        if task not in self.区.任务:
            raise PermissionError("未授权的任务名")
        任务 = self.区.任务[task]
        开始 = time.monotonic()
        结果 = api_执行(
            self.服务,
            self.区.api_定位(任务.目录),
            [任务.命令, *任务.参数],
            timeout_sec,
            arg_输出上限=self.服务.输出字符,
        )
        return {
            "exit_code": 结果.returncode,
            "stdout": 结果.stdout,
            "stderr": 结果.stderr,
            "elapsed_sec": round(time.monotonic() - 开始, 3),
        }
