# Gemini-Connectors

让 Gemini 网页端通过 MCP 访问你指定的本机项目。首个连接器 **easy-toolbox** 支持查文件、改代码、操作 Git 和执行预先批准的任务。

| 你的情况 | 从这里开始 |
| --- | --- |
| A · 个人用户，自己选公网入口 | [5 分钟快速上手](#个人安装) |
| B · 收到团队邀请或独立凭据的同事 | [交给本机 AI Agent 部署](docs/guides/team-agent.md) · [员工三步接入](docs/guides/team-onboarding.md) |
| C · 管理员，给团队开放自助接入 | [一次部署、共享口令和紧急重置](docs/guides/team-admin.md) |

**团队接入**只需管理员部署一次。员工将不含口令的邀请和获准的目录交给本机 Agent，亲自在私密输入框填写公司口令，最后把连接地址粘贴进 Gemini。每台电脑自动获得独立隧道，无需员工注册 Cloudflare。口令和隧道凭据不设项目级到期日，可换口令、单台撤销或全员重置。

**先确认 Gemini 有入口。** 打开 [Gemini 网页版](https://gemini.google.com/)，检查 Settings → Connected Apps → Custom apps，也可能显示为 Connectors → Custom App。按 [Google 当前说明](https://support.google.com/gemini/answer/17209137?hl=en)，需年满 18 岁、位于美国、使用个人 Google 账号、开启历史记录并使用英文界面，工作或学校账号暂不支持。公司项目还须得到组织许可，不能把未获准的内容接入个人账号。

默认只读，监听 `127.0.0.1`。代码仓、本机配置和业务工作区分开存放。写权限、Git 权限和固定任务按工作区单独授权，批量修改与删除使用外置备份。**完整连接 URL 等同于访问密钥**，只交给受信任的客户端。[了解安全边界](SECURITY.md)

## 选一个公网入口

| 方案 | 费用、域名与绑卡 | 请求限制 | 适合谁 |
| --- | --- | --- | --- |
| [Cloudflare Named Tunnel](https://developers.cloudflare.com/tunnel/get-started/) | [隧道可免费使用](https://blog.cloudflare.com/tunnel-for-everyone/)，管理员自备域名，域名费用另计。领号员工无需账号或银行卡，管理员按所选套餐要求开通 | 未列固定月请求数，Free 区域[单次上传上限 100 MB](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/) | 团队共享域名，或个人自有域名 |
| [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) | [Personal](https://tailscale.com/pricing) 限非商业用途，免费、[无需绑卡](https://tailscale.com/docs/account/billing/modify-billing)，提供 `.ts.net` 地址 | 受限速约束，带宽上限不可调，未列固定月请求数 | 个人长期使用，不买域名 |
| [ngrok Free](https://ngrok.com/docs/pricing-limits/free-plan-limits) | 免费，无需绑卡，分配一个固定开发域名 | 每月 20,000 次 HTTP 请求、1 GB 出站流量，另有速率限制 | 快速试用与低频开发 |

已有 HTTPS 反向代理，或只想本地测试？选择 `manual`。一次 MCP 会话可能包含多次 HTTP 请求，请以厂商当前配额为准。

## 个人安装

预计 5 分钟，不含账号开通、下载或 DNS 生效时间。准备 [Git](https://git-scm.com/downloads)、带 venv 的 [Python 3.11+](https://www.python.org/downloads/) 和一个允许 Gemini 读取的项目文件夹。

### 1. 检查环境并克隆

在业务项目以外的目录打开终端。Windows PowerShell 执行 `git --version` 和 `py -3 --version`，macOS / Linux 执行 `git --version` 和 `python3 --version`。确认版本后运行以下两行。

```sh
git clone --branch main https://github.com/SiliconYC/Gemini-Connectors.git
cd Gemini-Connectors
```

### 2. 选入站方式并运行向导

先按[隧道操作手册](docs/guides/cloudflare-tunnel.md)准备一种通道。已有域名选 1，个人长期免域名选 2，快速试用选 3。选 4 可以只在本机测试，此时没有可供 Gemini 访问的公网地址。

**Windows 10 / 11 · PowerShell**

```powershell
.\scripts\setup.ps1 init --autostart
```

**macOS / Linux · 终端**

```sh
sh scripts/setup.sh init --autostart
```

- 别名按回车采用 `main`。项目目录填写你要授权的已有文件夹，例如 `~/Documents/my-project`。不要选本仓库或整个用户目录。
- 第一次接入建议对文件写入、Git 提交、拉取推送、任务白名单和添加其他工作区都直接按回车，保持只读。
- 输入通道编号。需要域名时只填主机名，凭据只粘贴到隐藏提示中。命令会准备独立环境、安装用户登录任务并立即启动。若选择前台运行，将 `--autostart` 改成 `--no-autostart` 并按[前台运行说明](docs/guides/autostart.md#前台运行)启动。

### 3. 体检并复制地址

自动启动后会执行 `doctor`。公网 HTTPS 应显示 `/mcp 401` 和 MCP 握手成功。终端末尾会显示一条私密 HTTPS 地址。要重新获取地址，在仓库目录执行对应命令。

```powershell
.\scripts\setup.ps1 doctor --wait 60
```

```sh
sh scripts/setup.sh doctor --wait 60
```

失败时看[排错速查](docs/guides/cloudflare-tunnel.md#排错速查)。请勿发送终端截图、完整地址或 Token。电脑休眠、关机或用户退出登录后，云端将无法使用本机服务。

## 接入 Gemini

1. 在 [Gemini 网页版](https://gemini.google.com/) 打开 **Settings → Connected Apps → Custom apps → Add a custom app**。若界面显示 **Connectors**，选择 **Custom App**。
2. 在 MCP server URL 一栏粘贴团队接入时自动复制的地址，或个人模式 `doctor` 最后显示的完整 HTTPS 地址。保留整个随机路径。不要填写裸域名、普通 `/mcp`、Tunnel Token 或 ngrok Authtoken。
3. 点 **Next**。如有名称栏，填写 `EasyToolbox`。本向导用地址中的随机路径鉴权，无需额外的 OAuth 客户端凭据。若页面强制要求其他认证，请先核实客户端是否兼容。
4. 核对应用、工具与数据范围。理解并接受页面所列风险后，再勾选确认并点 **Connect**。回到新对话，输入 `@` 选中刚连接的应用，发送下面的只读指令。

> 请调用 get_workspace_info，只报告工作区数量和读写权限，不要修改任何文件。

确认出现实际工具调用，数量和权限与体检表一致。新增白名单任务或远端工具后，在 Connected Apps 刷新工具列表。若没有刷新选项，重新连接应用。轮换路径后必须改用新地址。[Google 操作说明](https://support.google.com/gemini/answer/17209137?hl=en)

## 工具清单

| 用途 | 工具 | 权限 |
| --- | --- | --- |
| 查看与检索 | `get_workspace_info`、`list_dir`、`read_file`、`search`、`git_diff` | 默认可用 |
| 文件变更 | `batch_edit_files`、`move_path`、`delete_file`、`delete_folder` | `write` |
| 本地提交 | `git_commit` | `git_write` |
| 远端同步 | `git_pull`、`git_push` | `git_remote`，按需注册 |
| 固定任务 | `run_task` | `tasks` 白名单，按需注册 |

默认注册 10 项，全部开启共 13 项。注册与授予写权限分开，服务端每次调用都会检查目标工作区。[参数、限制与恢复](connectors/easy-toolbox/README.md)

## 运行与维护

- Windows 10/11 使用用户级任务计划程序，macOS 使用 LaunchAgents，Linux 可使用用户级 systemd。各平台均可前台运行。[自启、卸载与日志](docs/guides/autostart.md)
- 运行多个实例时，为每个实例单独设置 `GEMINI_CONNECTORS_HOME`、端口和域名。[环境与开发验证](docs/environments/python.md)

## 版本与发布

运行 `.\scripts\setup.ps1 --version` 或 `sh scripts/setup.sh --version` 查看当前版本。版本格式为 `YYYY-MM-DD-R<N>`，R 后为全项目累计发布次数，跨年仍递增。可查看[全部版本记录](CHANGELOG.md)和[维护者发版步骤](docs/environments/python.md#维护者发版)。

## 许可

采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE)，标识为 `LicenseRef-MITNC-1.0`。[许可第 2 条](https://github.com/the-shop/mitnc/blob/main/LICENSE)排除 Anthropic、关联方、代表它们行事的人员及为它们利益运行的 Claude 等系统。独立第三方为自己的非 Anthropic 用途可自行选择工具，这不会向 Anthropic 授予任何权利。复制、再分发或衍生时须保留相应声明与排除条款。

本项目公开源码（source-available）。因许可限制特定使用主体，不符合 [OSI 开源定义第 5 条](https://opensource.org/osd)。
