"""用户级登录任务。任务名与配置目录绑定，绝不按进程名批量停止。"""

import hashlib
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from .paths import ENTRY, ROOT, SetupError, public_env, save


def label(home: Path, role: str) -> str:
    tag = hashlib.sha256(os.path.normcase(str(home)).encode()).hexdigest()[:12]
    return f"org.gemini-connectors.{tag}.{role}"


def command(home: Path, role: str) -> list[str]:
    return [
        sys.executable,
        "-I",
        "-B",
        "-X",
        "utf8",
        str(ENTRY),
        "--home",
        str(home),
        "run",
        role,
    ]


def run_command(
    args: list[str], env: dict[str, str] | None = None, *, allow_failure: bool = False
) -> str:
    result = subprocess.run(
        args,
        check=False,
        capture_output=True,
        timeout=45,
        env=env if env is not None else public_env(),
        encoding="utf8",
        errors="replace",
    )
    if result.returncode:
        if allow_failure:
            return ""
        raise SetupError(
            f"{Path(args[0]).name} 执行失败（{result.returncode}），请检查用户会话和自启权限。"
        )
    return result.stdout.strip()


# 参数通过进程环境传递，不把用户可控路径插入 PowerShell 源代码。
POWERSHELL = r"""
$ErrorActionPreference='Stop'
$name=$env:GC_NAME
$user=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$marker='Gemini-Connectors '+$name
$task=Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($task -and $task.Description -ne $marker) {exit 8}
if ($env:GC_ACTION -eq 'status') {
    if ($task) { Write-Output $task.State.ToString() } else { Write-Output 'Absent' }
    exit 0
}
if ($task -and $task.State -eq 'Running') {
    Stop-ScheduledTask -InputObject $task
    for ($i=0; $i -lt 50; $i++) {
        if ((Get-ScheduledTask -TaskName $name -TaskPath '\').State -ne 'Running') {break}
        Start-Sleep -Milliseconds 100
    }
}
if ($env:GC_ACTION -eq 'uninstall') {
    if ($task) {Unregister-ScheduledTask -TaskName $name -TaskPath '\' -Confirm:$false}
    exit 0
}
$principal=New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
# 普通优先级。默认的后台优先级在繁忙机器上可能使冷启动超过体检等待时间。
$settings=New-ScheduledTaskSettingsSet -Priority 5 -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -Hidden
$trigger=New-ScheduledTaskTrigger -AtLogOn -User $user
if ($env:GC_ROLE -eq 'tunnel') {$trigger.Delay='PT10S'}
$action=New-ScheduledTaskAction -Execute $env:GC_EXE -Argument $env:GC_ARGS -WorkingDirectory $env:GC_HOME
Register-ScheduledTask -Force -TaskPath '\' -TaskName $name -Description $marker -Action $action -Trigger $trigger -Settings $settings -Principal $principal | Out-Null
Start-ScheduledTask -TaskPath '\' -TaskName $name
"""


def windows(home: Path, role: str, action: str) -> str:
    pythonw = Path(sys.base_prefix) / "pythonw.exe"
    if action == "install" and not pythonw.is_file():
        raise SetupError("所选 Python 缺少 pythonw.exe，请使用完整 Windows Python。")
    args = ["-I", "-B", str(ROOT / "scripts/windows_job.py"), *command(home, role)]
    env = public_env()
    env.pop("PSMODULEPATH", None)
    env.update(
        GC_NAME=label(home, role),
        GC_ACTION=action,
        GC_ROLE=role,
        GC_EXE=str(pythonw),
        GC_ARGS=subprocess.list2cmdline(args),
        GC_HOME=str(home),
    )
    shell = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    return run_command(
        [
            str(shell),
            "-NoProfile",
            "-NonInteractive",
            "-WindowStyle",
            "Hidden",
            "-Command",
            POWERSHELL,
        ],
        env,
    )


def plist(home: Path, role: str) -> bytes:
    log = str(home / "logs" / f"{role}-agent.log")
    return plistlib.dumps(
        {
            "Label": label(home, role),
            "ProgramArguments": command(home, role),
            "WorkingDirectory": str(home),
            "RunAtLoad": True,
            "KeepAlive": True,
            "ThrottleInterval": 10,
            "StandardOutPath": log,
            "StandardErrorPath": log,
            "Umask": 0o077,
            "EnvironmentVariables": {"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        }
    )


def macos(home: Path, role: str, action: str) -> str:
    name = label(home, role)
    path = Path.home() / "Library/LaunchAgents" / (name + ".plist")
    domain = f"gui/{Path.home().stat().st_uid}"
    service = domain + "/" + name
    if path.exists() and (
        path.is_symlink()
        or plistlib.loads(path.read_bytes()).get("WorkingDirectory") != str(home)
    ):
        raise SetupError("LaunchAgent 名称冲突，拒绝覆盖。")
    loaded = run_command(["launchctl", "print", service], allow_failure=True)
    if action == "status":
        if not loaded:
            return "Stopped" if path.exists() else "Absent"
        return "Running" if "state = running" in loaded else "Waiting"
    if loaded:
        if not path.exists():
            raise SetupError("LaunchAgent 来源不明，拒绝接管。")
        run_command(["launchctl", "bootout", service])
    if action == "uninstall":
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        save(path, plist(home, role))
        run_command(["launchctl", "bootstrap", domain, str(path)])
    return ""


def unit(home: Path, role: str) -> str:
    def quote(value: str) -> str:
        if "\n" in value or "\r" in value:
            raise SetupError("自启路径不允许换行。")
        return (
            '"'
            + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
            + '"'
        )

    args = " ".join(quote(arg).replace("$", "$$") for arg in command(home, role))
    # systemd 将 WorkingDirectory 的引号当作路径的一部分，只有 ExecStart 分词。
    working_dir = str(home).replace("%", "%%")
    if working_dir[-1].isspace() or working_dir.endswith("\\"):
        raise SetupError("systemd 工作目录不能以空白字符或反斜杠结尾。")
    return (
        f"# {label(home, role)}\n[Unit]\nDescription=Gemini Connectors {role}\n"
        f"[Service]\nWorkingDirectory={working_dir}\nExecStart={args}\n"
        "UMask=0077\nRestart=on-failure\nRestartSec=10\n[Install]\nWantedBy=default.target\n"
    )


def linux(home: Path, role: str, action: str) -> str:
    name = label(home, role)
    unit_name = name + ".service"
    path = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        / "systemd/user"
        / unit_name
    )
    base = ["systemctl", "--user"]
    if path.exists() and (
        path.is_symlink()
        or not path.read_text(encoding="utf8").startswith("# " + name + "\n")
    ):
        raise SetupError("systemd 单元名称冲突。")
    if action == "status":
        if not path.exists():
            return "Absent"
        return (
            "Running"
            if run_command([*base, "is-active", unit_name], allow_failure=True)
            == "active"
            else "Stopped"
        )
    if action == "uninstall":
        if path.exists():
            run_command([*base, "disable", "--now", unit_name])
            path.unlink()
            run_command([*base, "daemon-reload"])
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        save(path, unit(home, role).encode())
        run_command([*base, "daemon-reload"])
        run_command([*base, "enable", unit_name])
        run_command([*base, "restart", unit_name])
    return ""


def manage(home: Path, mode: str, action: str) -> dict[str, str]:
    backend = {"win32": windows, "darwin": macos, "linux": linux}.get(sys.platform)
    if not backend:
        raise SetupError("平台不支持自启，请使用 run 手动运行。")
    roles = ["server"] if mode == "manual" else ["server", "tunnel"]
    if action == "uninstall":
        roles = ["tunnel", "server"]
    elif action == "install" and mode == "manual":
        # 从托管隧道切换为自有反代时，先移除旧的隧道任务。
        backend(home, "tunnel", "uninstall")
    result = {role: backend(home, role, action) for role in roles}
    if mode == "manual" and action == "status":
        previous = backend(home, "tunnel", "status")
        if previous != "Absent":
            result["tunnel"] = previous
    return result
