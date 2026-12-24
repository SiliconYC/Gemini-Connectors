# ◑ 导入
import ntpath
import os
import stat
from fnmatch import fnmatchcase
from pathlib import Path, PureWindowsPath

# ◕ 功能
敏感模式 = (
    ".git",
    ".env",
    ".env.*",
    "*.env",
    "*.dpapi",
    "*.token",
    ".ssh",
    ".aws",
    ".cloudflared",
    ".gnupg",
    ".kube",
    ".netrc",
    "_netrc",
    ".npmrc",
    ".pypirc",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "id_rsa",
    "id_rsa.*",
    "id_ed25519",
    "id_ed25519.*",
    "credentials*.json",
    "credentials.dat",
    "team.json",
    "team-invite.md",
    ".dev.vars",
    ".dev.vars.*",
    ".wrangler",
    "*secret*",
    ".gemini-connectors",
)


def api_敏感(arg_名称: str) -> bool:
    return any(fnmatchcase(arg_名称.casefold(), 模式) for 模式 in 敏感模式)


def api_保留名(arg_名称: str) -> bool:
    # Python 3.13 起使用 ntpath，确保各平台同样拦截 Windows 设备名。
    检查 = getattr(ntpath, "isreserved", None)
    if 检查 is not None:
        return 检查(arg_名称)
    return PureWindowsPath(arg_名称).is_reserved()


def api_链接(arg_路径: Path) -> bool:
    try:
        状态 = arg_路径.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(状态.st_mode) or (
        os.name == "nt"
        and bool(状态.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    )


def api_检查根(arg_根: Path, arg_可写: bool) -> Path:
    根 = arg_根.expanduser()
    if not 根.is_absolute() or not 根.is_dir():
        raise ValueError(f"工作区必须是已存在的绝对目录 {根}")
    根 = 根.resolve(strict=True)
    危险 = [Path.home(), Path.home() / ".ssh"]
    if os.name == "nt":
        危险.extend(
            Path(根.anchor) / 项
            for 项 in ("Windows", "Program Files", "Program Files (x86)", "ProgramData")
        )
    else:
        危险.extend(
            map(
                Path,
                (
                    "/etc",
                    "/usr",
                    "/bin",
                    "/sbin",
                    "/var",
                    "/System",
                    "/Library",
                    "/Applications",
                ),
            )
        )
    if arg_可写 and (根 == 根.parent or 根 in {项.resolve() for 项 in 危险}):
        raise ValueError(f"禁止可写的危险根目录 {根}")
    if any(map(api_敏感, 根.parts)):
        raise ValueError("工作区不能位于敏感目录内")
    return 根


def api_路径(
    arg_根: Path,
    arg_输入: str,
    arg_保护: tuple[str, ...] = (),
    *,
    arg_变更: bool = False,
    arg_整树: bool = False,
) -> Path:
    if not arg_输入.strip() or "\0" in arg_输入:
        raise ValueError("路径为空或含空字节")
    文本 = arg_输入.replace("\\", "/")
    路径 = Path(文本)
    if (
        ".." in 路径.parts
        or 文本.startswith("//")
        or (PureWindowsPath(文本).anchor and not 路径.is_absolute())
    ):
        raise PermissionError("拒绝路径穿越、跨盘或设备路径")
    if arg_根.resolve(strict=True) != arg_根 or not arg_根.is_dir():
        raise PermissionError("工作区根目录已改变")
    目标 = arg_根 / 路径
    if not 目标.is_relative_to(arg_根):
        raise PermissionError("路径越出工作区")
    当前 = arg_根
    for 段 in 目标.relative_to(arg_根).parts:
        if (
            api_敏感(段)
            or ":" in 段
            or 段.endswith((" ", "."))
            or api_保留名(段)
            or (
                os.name == "nt"
                and "~" in 段
                and 段.split("~")[-1].split(".")[0].isdigit()
            )
        ):
            raise PermissionError(f"敏感或非法路径段 {段}")
        当前 /= 段
        if api_链接(当前):
            raise PermissionError("不允许符号链接或目录联接")
    实际 = 目标.resolve()
    if not 实际.is_relative_to(arg_根) or any(
        map(api_敏感, 实际.relative_to(arg_根).parts)
    ):
        raise PermissionError("真实路径越界或敏感")
    if 实际.is_file() and 实际.stat().st_nlink > 1:
        raise PermissionError("不允许多重硬链接")
    if arg_变更:
        if 实际 == arg_根:
            raise PermissionError("禁止操作工作区根目录")
        相对 = 实际.relative_to(arg_根).as_posix().casefold()
        for 项 in arg_保护:
            保护 = 项.replace("\\", "/").strip("/").casefold()
            if (
                保护 == "."
                or 相对 == 保护
                or 相对.startswith(保护 + "/")
                or (arg_整树 and 保护.startswith(相对 + "/"))
            ):
                raise PermissionError("受保护路径")
    return 实际
