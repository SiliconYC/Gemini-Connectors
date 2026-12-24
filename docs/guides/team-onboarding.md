# 员工接入 · 约 2 分钟

准备管理员发来的**邀请**和公司密码管理器里的**当前共享口令**。无需注册 Cloudflare、手动分配域名或等待审批。首次下载和账号开通可能需要额外时间。

## 1. 把邀请交给本机 Agent

打开 [Gemini](https://gemini.google.com/) 确认能添加自定义应用，且公司允许该账号处理指定项目。把邀请文本发给能操作电脑的 AI Agent，补一句「只允许读取我的这个项目」，附上该项目的完整目录。邀请已包含[部署说明](team-agent.md)和公司申请地址。**不要附口令。**

没有 Agent 时，安装 [Git](https://git-scm.com/downloads) 和带 Tk 的 [Python 3.11+](https://www.python.org/downloads/)，在业务目录以外打开终端，运行以下命令。将示例地址换成邀请里的地址。

```sh
git clone --branch main https://github.com/SiliconYC/Gemini-Connectors.git
cd Gemini-Connectors
```

Windows PowerShell 运行

```powershell
.\scripts\setup.ps1 team join --server https://apply.example.com --prompt --copy-url
```

macOS / Linux 运行

```sh
sh scripts/setup.sh team join --server https://apply.example.com --prompt --copy-url
```

首次手动接入时，别名按回车用 `main`，粘贴获准的项目目录。文件写入、Git、任务和其他工作区都按回车跳过即可保持只读。若没有 Tk，去掉 `--prompt --copy-url`，在自己的私密终端隐藏输入，体检后自行运行 `doctor` 查看完整地址。

## 2. 在本机填写口令

先打开 Gemini → Settings → Connected Apps → Custom apps → Add a custom app，或 Connectors → Custom App。在本机弹窗里核对申请地址，再输入共享口令。脚本自动申请这台电脑专属的通道、安装登录自启并体检。**口令只在申请时使用。不要把它发给 Agent 或放进命令行。**

## 3. 粘贴地址，连接并验证

体检通过后，60 秒内把剪贴板内容粘贴到 Gemini 的 MCP server URL 栏。点击 Next，核对工具及风险提示，同意后点 Connect。新对话用 `@` 选中应用，发送「请调用 get_workspace_info，只报告工作区数量和读写权限，不要修改文件」。[详细步骤](../../README.md#接入-gemini)

**完整地址等同访问密钥，不能转发给其他人。** 每台电脑单独申请。公司更换共享口令不会影响已接入的电脑。

## 常见问题

以下为 Windows 命令，在仓库根目录运行。macOS / Linux 将 `.\scripts\setup.ps1` 换成 `sh scripts/setup.sh`。

| 遇到的情况 | 处理 |
| --- | --- |
| 错过 60 秒 | `.\scripts\setup.ps1 team copy-url`，体检后重新复制 |
| 申请报 401 或 429 | 核对服务地址与密码管理器中的现用口令。多次输错请等一分钟，仍受限请管理员检查配额 |
| 公网 `/mcp` 返回 401 | 体检中的预期结果。受保护入口还须握手和读取工具成功 |
| 中途断网或未完成 | 重新执行原接入命令，保留本机登记 |
| 重启后不通 | `.\scripts\setup.ps1 team status` 和 `.\scripts\setup.ps1 doctor --redact --wait 60`，再看[自启排错](autostart.md) |
| 需要更改目录或权限 | 在本人终端运行 `.\scripts\setup.ps1 team join`，选择添加或编辑。权限按工作区设置 |
| 公司全员重置 | 从密码管理器取新口令，执行 `.\scripts\setup.ps1 team join --non-interactive --prompt --copy-url`，在 Gemini 更新地址 |
| 不再使用 | 执行 `.\scripts\setup.ps1 team leave` 并确认，删除 Gemini 里的应用。本机项目和备份保留 |
| 端口冲突、找不到 Python、安装脚本受限 | 见[环境说明](../environments/python.md)和[排错速查](cloudflare-tunnel.md#排错速查)，不要停止其他服务或删除已有配置 |

## 单独发号

仅当管理员另行发了**固定子域名和单条 Tunnel Token**时使用。自己在私密终端执行上方克隆命令，再运行以下一条。替换示例子域名，按提示选择目录并隐藏输入 Token，复制末尾的完整地址，按第 3 步连接。不要让 Agent 读取这次终端输出。单独发号设备由管理员独立吊销。

```powershell
.\scripts\setup.ps1 init --mode cloudflare-token --domain mcp-alice-win.example.com --autostart
```

```sh
sh scripts/setup.sh init --mode cloudflare-token --domain mcp-alice-win.example.com --autostart
```
