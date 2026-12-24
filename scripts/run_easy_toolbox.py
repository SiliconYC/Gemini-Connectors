# ◑ 导入
import io
import os
import sys
from pathlib import Path


# ◕ 功能
def api_运行() -> None:
    sys.dont_write_bytecode = True
    os.environ["PYTHONUTF8"] = "1"
    for 流 in (sys.stdout, sys.stderr):
        if isinstance(流, io.TextIOWrapper):
            流.reconfigure(encoding="utf-8")
    根 = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(根), str(根 / "connectors/easy-toolbox")]
    from src.server import api_启动

    api_启动()


# ◍ 运行
if __name__ == "__main__":
    try:
        api_运行()
    except (OSError, TypeError, ValueError, RuntimeError) as 错误:
        sys.exit(f"[错误] {错误}")
