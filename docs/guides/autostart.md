# 登录自启与运行排错

下列命令均在仓库根目录运行。macOS 和 Linux 将 `.\scripts\setup.ps1` 换为 `sh scripts/setup.sh`。自定义 `GEMINI_CONNECTORS_HOME` 后，每次管理时需使用同一目录。每个目录对应一组独立标识，不会按进程名批量停止其他服务。

## 常用命令

**Windows PowerShell** · 安装或重新加载

```powershell
.\scripts\setup.ps1 autostart install
.\scripts\setup.ps1 doctor --wait 60
```

**macOS / Linux** · 安装或重新加载

```sh
sh scripts/setup.sh autostart install
sh scripts/setup.sh doctor --wait 60
```

`install` 安装或更新用户任务，并立即启动。修改配置、切换隧道或移动代码仓后重跑。`init --autostart` 会执行安装并等待体检。`init --no-autostart` 只跳过安装，不会卸载现有任务。

停止并取消登录启动时，Windows 执行 `.\scripts\setup.ps1 autostart uninstall`，macOS / Linux 执行 `sh scripts/setup.sh autostart uninstall`。本机配置、备份、凭据和云端资源保留。**删除代码仓或 Python 环境前请先卸载自启。**

## 前台运行

运行 `.\scripts\setup.ps1 run server`。在另一个终端运行 `.\scripts\setup.ps1 run tunnel`。`manual` 模式跳过第二条，自行维护反代。在第三个终端运行 `.\scripts\setup.ps1 doctor`，完成后用 Ctrl+C 停止前台进程。使用前台模式前请停止同一配置的自启实例。

## 平台差异

| 平台 | 登录方式 | 行为 |
| --- | --- | --- |
| Windows 10 / 11 | 用户级任务计划程序 | 普通权限、交互式登录、隐藏执行。服务立即触发，隧道延迟 10 秒，失败每分钟重试、最多 3 次，无运行时限。`pythonw.exe` 与 Windows 作业对象负责静默运行和进程树退出 |
| macOS | `~/Library/LaunchAgents/` | `RunAtLoad` 和 `KeepAlive`，10 秒节流。`launchctl bootstrap` 加载，`bootout` 卸载 |
| Linux | 用户级 systemd | `systemctl --user`，登录后启动，失败 10 秒后重试。没有用户服务管理器时可前台运行 |

标识为 `org.gemini-connectors.<目录摘要>.server` 和 `.tunnel`，由 `autostart status` 显示。`manual` 仅安装服务。登录延迟只适用于登录触发器，手动安装后隧道会主动等待本机实例通过回源校验。

## 查状态与日志

重启后先登录安装时的用户，等待十几秒再检查。只查看状态时不必重装。以下日志路径使用默认配置目录，若自定义了 `GEMINI_CONNECTORS_HOME`，请改用该目录下的 `logs`。`manual` 模式只有服务日志。不要上传原始日志或包含私密 URL 的体检输出。

**Windows PowerShell**

```powershell
.\scripts\setup.ps1 autostart status
Get-ScheduledTask -TaskName 'org.gemini-connectors.*' | Select-Object TaskName, State
Get-NetTCPConnection -LocalPort 8765 -State Listen
.\scripts\setup.ps1 doctor --wait 60
```

```powershell
Get-Content "$HOME\.gemini-connectors\logs\server.log" -Tail 30
Get-Content "$HOME\.gemini-connectors\logs\tunnel.log" -Tail 30
```

需手动维护单个任务时，用 `autostart status` 输出的完整任务名。停止时先隧道后服务，启动时先服务后隧道。按需分别运行。

```powershell
Stop-ScheduledTask -TaskName (Read-Host 'Task name to stop')
```

```powershell
Start-ScheduledTask -TaskName (Read-Host 'Task name to start')
```

**macOS / Linux**

```sh
sh scripts/setup.sh autostart status
sh scripts/setup.sh doctor --wait 60
tail -n 30 ~/.gemini-connectors/logs/*.log
```

macOS 的 `*-agent.log` 接收启动器输出。按需复制具体标识，以下命令只查一个任务。

```sh
printf 'LaunchAgent label: '
read -r label
launchctl print "gui/$(id -u)/$label"
```

Linux 的 systemd 用户单元可单独查询。

```sh
printf 'Unit label without .service: '
read -r label
systemctl --user status "$label.service"
```

- `Running` 表示任务在运行，仍需 `doctor` 验证 HTTP 和 MCP。`Absent` 表示没有任务，主动选择前台运行时允许跳过。
- `Ready` 或 `Stopped` 时核对 Python 与代码仓路径、端口冲突及配置目录权限。用前台命令复现故障时，先卸载任务，避免与自动重试竞争。
- 旧版手工任务与新向导独立。不要直接覆盖旧配置、删除目录或把两个实例指向同一端口。[隧道故障与迁移](cloudflare-tunnel.md)

## 识别旧版 Windows 任务

已有部署可能使用以下固定名称。可运行 `Get-ScheduledTask -TaskName 'EasyToolbox-Server','EasyToolbox-Cloudflared'` 只读查看。向导的 `install` 和 `uninstall` 不接管这些任务。

| 旧任务名 | 当前用户登录时 | 原有本机脚本 | 日志 |
| --- | --- | --- | --- |
| `EasyToolbox-Server` | 立即 | `start-easy-toolbox.ps1` | `logs/server.log` |
| `EasyToolbox-Cloudflared` | 延迟 10 秒 | `start-cloudflared-win.ps1` | `logs/cloudflared.log` |

上表中的文件均位于旧部署的用户配置目录。新版 `doctor` 只识别向导创建的配置，出现“拒绝接管”时请用现有部署的检查工具，勿覆盖配置或重置凭据。仅在维护旧实例时才把前面的手动启停命令换成旧任务名，按原方案保留其本机脚本。新安装无需创建这些文件。
