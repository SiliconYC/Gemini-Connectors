# ◑ 导入
import argparse
import io
import json
import sys
from pathlib import Path


# ◕ 功能
def api_初始化() -> None:
    sys.dont_write_bytecode = True
    for 流 in (sys.stdin, sys.stdout, sys.stderr):
        if isinstance(流, io.TextIOWrapper):
            流.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from shared.backup.storage import api_原子写入
    from shared.config.settings import api_配置路径, 配置_类

    解析 = argparse.ArgumentParser(description="添加本机工作区")
    解析.add_argument("--config")
    解析.add_argument("--alias")
    解析.add_argument("--root")
    解析.add_argument("--write", action="store_true")
    解析.add_argument("--force", action="store_true")
    参数 = 解析.parse_args()
    文件 = api_配置路径(参数.config)
    交互 = 参数.root is None
    别名 = 参数.alias or (
        (input("[提示] 工作区别名 [main] ").strip() or "main") if 交互 else "main"
    )
    路径 = (input("[提示] 本地目录 ") if 交互 else 参数.root).strip()
    if len(路径) >= 2 and 路径[0] == 路径[-1] and 路径[0] in "'\"":
        路径 = 路径[1:-1]
    路径 = 路径.replace("\\ ", " ")
    可写 = 参数.write or (
        交互 and input("[提示] 允许写入？[y/N] ").strip().lower() in ("y", "yes")
    )
    数据 = {"version": 1, "default_workspace": 别名, "workspaces": {}}
    if 文件.exists():
        数据 = json.loads(文件.read_text(encoding="utf-8-sig"))
        if not isinstance(数据, dict) or not isinstance(数据.get("workspaces"), dict):
            raise ValueError("已有配置格式错误")
        if 别名 in 数据["workspaces"] and not 参数.force:
            raise ValueError("别名已存在，需要替换时使用 --force")
    数据["workspaces"][别名] = {
        "root": 路径,
        "write": 可写,
        "git_write": False,
        "git_remote": False,
    }
    配置 = 配置_类.model_validate_json(json.dumps(数据))
    配置.api_预检(文件)
    文件.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    api_原子写入(文件, (配置.model_dump_json(by_alias=True, indent=2) + "\n").encode())
    print(f"[完成] 已配置 {别名}，文件 {文件}")


# ◍ 运行
if __name__ == "__main__":
    try:
        api_初始化()
    except (OSError, ValueError, RuntimeError, EOFError) as 错误:
        sys.exit(f"[错误] {错误}")
