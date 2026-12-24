# 员工接入 · 约 2 分钟

准备好管理员私发的子域名和单条 Tunnel Token，以及 [Git](https://git-scm.com/downloads)、[Python 3.11+](https://www.python.org/downloads/) 和获准接入的项目。先确认 [Gemini 账号符合条件](../../README.md)，且组织允许使用该账号处理项目。无需注册 Cloudflare。首次下载可能需要额外时间。

## 1. 安装并开启登录自启

在业务目录以外打开终端。优先粘贴管理员发来的两行命令，里面已经填好域名。如果只收到域名和 Token，选择下面一组，**逐行运行**。提示输入子域名时只粘贴域名。

**Windows PowerShell**

```powershell
git clone --branch main https://github.com/SiliconYC/Gemini-Connectors.git
powershell.exe -NoProfile -File .\Gemini-Connectors\scripts\setup.ps1 init --mode cloudflare-token --autostart
```

**macOS 终端**

```sh
git clone --branch main https://github.com/SiliconYC/Gemini-Connectors.git
sh ./Gemini-Connectors/scripts/setup.sh init --mode cloudflare-token --autostart
```

## 2. 选项目，粘贴 Token

工作区别名按回车使用 `main`。拖入或粘贴已有项目目录。文件写入、Git、任务白名单和继续添加工作区都按回车跳过。看到 `Tunnel Token` 时粘贴单条凭据并按回车，输入不显示。不要把 Token 拼进命令行。

等待本机、公网 HTTPS、隧道进程和登录自启均显示 `OK`。以后登录电脑会自动启动，平时不用开着终端。

## 3. 接入 Gemini 并验证

打开 [Gemini 网页版](https://gemini.google.com/) → Settings → Connected Apps → Custom apps → Add a custom app，或 Connectors → Custom App。粘贴体检末尾的完整 HTTPS 地址，点 Next。核对工具并阅读风险提示，同意后连接。在新对话用 `@` 选中应用，发送「请调用 get_workspace_info，只报告工作区数量和读写权限，不要修改文件」。首次按默认值安装应显示一个只读工作区。[详细操作流程](../../README.md#接入-gemini)

**完整地址和 Token 都不要转发，包括发给管理员。** 换电脑时重新领号。

## 遇到问题

| 现象 | 处理 |
| --- | --- |
| 找不到 Git 或 Python | 安装后重开终端。脚本受限时见[环境说明](../environments/python.md) |
| 提示目录已存在 | 跳过克隆，在原来的父目录执行第二行 |
| 找不到项目 | 使用已有项目的完整路径，不能选本仓库或整个用户目录 |
| 体检失败或找不到地址 | 在原父目录执行下方对应命令。仍失败时只报告检查项、状态码和子域名 |
| Token 失效 | 联系管理员重新签发，只重跑第二行。沿用原域名和受保护路径，在询问沿用隧道凭据时选 `n`，粘贴新 Token |
| 配置目录或端口冲突 | 保留原配置，参照[排错速查](cloudflare-tunnel.md#排错速查)，不要删除旧目录或结束陌生进程 |

Windows PowerShell 复查命令

```powershell
powershell.exe -NoProfile -File .\Gemini-Connectors\scripts\setup.ps1 doctor --wait 60
```

macOS 复查命令

```sh
sh ./Gemini-Connectors/scripts/setup.sh doctor --wait 60
```
