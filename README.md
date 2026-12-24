# Gemini-Connectors

让 Gemini 网页端通过 MCP 访问你指定的本机项目。首个连接器 **easy-toolbox** 支持查文件、改代码、操作 Git 和执行预先批准的任务。

**已收到同事发来的域名和 Token？** 直接看[员工三步接入](docs/guides/team-onboarding.md)。给团队分配地址请看[管理员手册](docs/guides/team-admin.md)。

默认只读，监听 `127.0.0.1`。代码仓、本机配置和业务工作区分开存放。写权限、Git 权限和固定任务按工作区单独授权，批量修改与删除使用外置备份。**完整连接 URL 等同于访问密钥**，只交给受信任的客户端。[了解安全边界](SECURITY.md)

## 选一个公网入口

| 方案 | 费用、域名与绑卡 | 请求限制 | 适合谁 |
| --- | --- | --- | --- |
| [Cloudflare Named Tunnel](https://developers.cloudflare.com/tunnel/get-started/) | [隧道可免费使用](https://blog.cloudflare.com/tunnel-for-everyone/)，管理员自备域名，域名费用另计。领号员工无需账号或银行卡，管理员按所选套餐要求开通 | 未列固定月请求数，Free 区域[单次上传上限 100 MB](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/) | 团队共享域名，或个人自有域名 |
| [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) | [Personal](https://tailscale.com/pricing) 限非商业用途，免费、[无需绑卡](https://tailscale.com/docs/account/billing/modify-billing)，提供 `.ts.net` 地址 | 受限速约束，带宽上限不可调，未列固定月请求数 | 个人长期使用，不买域名 |
| [ngrok Free](https://ngrok.com/docs/pricing-limits/free-plan-limits) | 免费，无需绑卡，分配一个固定开发域名 | 每月 20,000 次 HTTP 请求、1 GB 出站流量，另有速率限制 | 快速试用与低频开发 |

已有 HTTPS 反向代理，或只想本地测试？选择 `manual`。一次 MCP 会话可能包含多次 HTTP 请求，请以厂商当前配额为准。

## 5 分钟快速上手

准备 Git、[Python 3.11+](https://www.python.org/downloads/)（含 venv）和一个已有项目目录。首次启动会联网安装依赖，耗时取决于网络。向导会在用户目录创建独立 Python 环境，无需激活环境。将下方地址换成仓库页面 **Code → HTTPS** 的克隆地址。

```sh
git clone https://github.com/<owner>/Gemini-Connectors.git
cd Gemini-Connectors
```

**Windows 10 / 11 · PowerShell**

```powershell
.\scripts\setup.ps1 init
.\scripts\setup.ps1 doctor
```

**macOS / Linux · 终端**

```sh
sh scripts/setup.sh init
sh scripts/setup.sh doctor
```

1. 输入工作区别名与实际目录，例如 `~/Documents/my-project`。首次使用建议所有写权限和任务都按回车跳过。
2. 选择隧道并按提示填写。Cloudflare 会按需下载便携客户端。Tailscale 或 ngrok 需先安装对应 CLI。[四种模式与非交互参数](docs/guides/cloudflare-tunnel.md)
3. 选择登录自启后会立即启动并自动运行 `doctor`。之后可随时单独运行 `doctor`。跳过自启时请按[前台运行说明](docs/guides/autostart.md)先启动服务。
4. 体检全部通过后，复制最后的私密 HTTPS 地址到 Gemini → Connectors → Custom App，核对工具再连接。建议先问「列出我的工作区和顶层目录，不要修改文件」。

首次使用前，请确认你的 Gemini 账号已提供 Custom App 入口。电脑关机、休眠或退出登录期间无法从云端访问。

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
- 已有旧版配置时，向导拒绝覆盖。可保留旧服务，另设 `GEMINI_CONNECTORS_HOME`、端口和域名。[环境与开发验证](docs/environments/python.md)

## 许可

采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE)，标识为 `LicenseRef-MITNC-1.0`。[许可第 2 条](https://github.com/the-shop/mitnc/blob/main/LICENSE)排除 Anthropic、关联方、代表它们行事的人员及为它们利益运行的 Claude 等系统。独立第三方为自己的非 Anthropic 用途可自行选择工具，这不会向 Anthropic 授予任何权利。复制、再分发或衍生时须保留相应声明与排除条款。

本项目公开源码（source-available）。因许可限制特定使用主体，不符合 [OSI 开源定义第 5 条](https://opensource.org/osd)。
