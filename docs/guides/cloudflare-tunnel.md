# 隧道配置与命令参考

收到专属域名和凭据时请直接看[员工手册](team-onboarding.md)。下文从代码仓根目录运行，macOS / Linux 将 `.\scripts\setup.ps1` 替换成 `sh scripts/setup.sh`。

## 先选一种通道

先完成 [README 的克隆步骤](../../README.md#个人安装)。下列三种方式只需选一种，直接执行对应的 `init` 命令，**无需再跑通用向导**。每次只选当前操作系统对应的那一行。首次按默认值建立只读工作区。成功后统一按[连接步骤](../../README.md#接入-gemini)在 Gemini 中验证。

### Tailscale Funnel · 个人免域名

1. [安装 Tailscale](https://tailscale.com/download)，打开应用登录。用 `tailscale status` 确认这台电脑在线。如 macOS 找不到命令，先在 Tailscale 应用中启用 CLI 集成，重开终端。
2. 按[官方前置条件](https://tailscale.com/docs/features/tailscale-funnel)确认已启用 MagicDNS、HTTPS 证书和 Funnel 权限。Funnel 提供公网访问。先运行 `tailscale funnel status` 确认当前机器没有要保留的同端口映射。
3. 运行以下引导命令。向导读取本机的 `.ts.net` 域名并加入允许列表，不需要手填域名或 Token。

```powershell
.\scripts\setup.ps1 init --mode tailscale-funnel --autostart
```

```sh
sh scripts/setup.sh init --mode tailscale-funnel --autostart
```

若首次授权需要浏览器，自启进程可能无法显示授权链接。先在仓库目录依次执行下方对应的两行命令，第二行保持前台运行。按终端链接在浏览器批准，仅在自己有管理权限的网络操作。

```powershell
.\scripts\setup.ps1 autostart uninstall
.\scripts\setup.ps1 run server
```

```sh
sh scripts/setup.sh autostart uninstall
sh scripts/setup.sh run server
```

在第二个终端运行以下命令。确认显示公网转发地址后，先在第二个终端、再在第一个终端按 Ctrl+C。回到仓库目录执行[重新安装并检查](autostart.md#常用命令)，避免手工映射与自启争用。

```sh
tailscale funnel http://127.0.0.1:8765
```

### ngrok Free · 快速试用

1. 注册 [ngrok](https://dashboard.ngrok.com/)，[安装 CLI](https://ngrok.com/download) 并用 `ngrok version` 验证。
2. 在控制台的 Domains 里找到账号分配的开发域名，另在 Your Authtoken 页面获取本人的 Authtoken。只需将它交给本机向导，不必把凭据写进 shell 历史。
3. 运行向导，在公网域名提示处粘贴域名，去掉 `https://` 和末尾斜杠。随后在隐藏提示处粘贴 Authtoken。若启动失败，检查是否有另一客户端占用同一域名或[免费配额](https://ngrok.com/docs/pricing-limits/free-plan-limits)已用尽。

```powershell
.\scripts\setup.ps1 init --mode ngrok --autostart
```

```sh
sh scripts/setup.sh init --mode ngrok --autostart
```

### Cloudflare Named Tunnel · 自有域名

1. 准备已由 Cloudflare 托管的域名。在[控制台](https://dash.cloudflare.com/)打开 Networking → Tunnels，创建一条远程管理的 Cloudflared 隧道，设备之间不要复用。
2. 复制这条隧道专用的 Tunnel Token。若页面只显示安装命令，取出其中 `eyJ` 开头的单条凭据。无需安装系统服务，也不要使用账号 API Token。
3. 添加 Published application 路由，子域名例如 `mcp-alice-win`，域名选择自己的区域，Path 留空，Type 选 HTTP，URL 填 `127.0.0.1:8765`。确认代理 CNAME 指向这条隧道。若界面要求先上线再添加路由，先执行下一步，隧道连上后返回完成路由。
4. 运行向导，输入完整子域名和单条 Tunnel Token。首次会按需下载并校验客户端。路由生效后重新运行 `doctor --wait 60`。[厂商说明](https://developers.cloudflare.com/tunnel/get-started/)

```powershell
.\scripts\setup.ps1 init --mode cloudflare-token --autostart
```

```sh
sh scripts/setup.sh init --mode cloudflare-token --autostart
```

## 公网入口

| `init --mode` | 前提 | 向导完成的工作 |
| --- | --- | --- |
| `cloudflare-token` | 管理员已在 Cloudflare 远程托管隧道配置路由和代理 CNAME | 发现已有 cloudflared，或按需从[官方稳定版](https://github.com/cloudflare/cloudflared/releases)下载便携文件到用户目录的 `bin`，核对 SHA-256，保存专属 Token |
| `tailscale-funnel` | 安装并登录 [Tailscale](https://tailscale.com/docs/features/tailscale-funnel)，开启 MagicDNS、HTTPS 与 Funnel 权限 | 从 `tailscale status --json` 读取本机 DNSName，使用 `tailscale funnel http://127.0.0.1:8765` 前台映射到 HTTPS。不要重复使用 `--bg` |
| `ngrok` | 安装 [ngrok CLI](https://ngrok.com/download)，准备账号固定域名和 Authtoken | 使用 ngrok HTTP 隧道，关闭本地请求检查，另生成配置目录内的 `scripts/start-ngrok.ps1` 或 `scripts/start-ngrok.sh`，可单独前台启动隧道 |
| `manual` | 自有 HTTPS 反代，或仅本机使用 | 只管理本机服务和 Host 白名单。域名留空则只做本机验证，不输出 Gemini URL |

公网域名示例为 `mcp-alice-win.example.com`，只填写域名。反向代理回源至 `http://127.0.0.1:8765`，保留完整路径，转发 GET、POST、MCP 协议头、`X-Connector-Challenge` 请求头和 `X-Connector-Proof` 响应头。不要缓存、记录私密路径或强制跳转登录。Host 可以保留公网域名或改写为回环地址。服务对未授权请求返回 `401`。

Cloudflare 用户可按[管理员手册](team-admin.md)自行创建一条隧道。向导只接受单条 Tunnel Token，运行时用进程环境传入，不调用系统服务安装。若当前架构没有便携产物或 GitHub 访问受限，请安装可信来源的 cloudflared 并加入 PATH。

## 非交互配置

```powershell
.\scripts\setup.ps1 init --non-interactive --mode manual --workspace "main=~/Documents/my-project" --workspace "docs=~/Documents/my-docs" --no-autostart
.\scripts\setup.ps1 init --non-interactive --mode manual --domain mcp-alice-win.example.com --write main --git-write main --autostart
```

- `--workspace 别名=目录` 可重复添加。已存在的别名不能直接转给新目录。首个别名为默认工作区。保留已有设置，新增工作区默认只读。`--write`、`--git-write`、`--git-remote` 分别附带目标别名，授予文件写入、本地提交、远端同步权限。需收回时用交互模式编辑该别名，或停服后修改本机配置并重启。
- `--tasks main=任务文件.json` 读取并替换该别名的任务映射，空对象可清除。只导入自己审查过的文件。示例内容为 `{"status":{"command":"git","args":["status","--short"],"cwd":"."}}`。
- `--domain` 指定公网域名，`--port` 指定本机端口。使用不同端口时须同步更改反代路由。仅本机模式不依赖外部隧道。
- 首次非交互运行默认为 `manual` 且不安装自启。Cloudflare 和 ngrok 分别使用临时环境变量 `CF_TUNNEL_TOKEN` 和 `NGROK_AUTHTOKEN`。不要将真实值拼到命令行、任务配置或仓库文件。不便安全注入时请使用交互式隐藏输入。
- 重跑默认保留路径。`--rotate-path` 生成新路径，重启后立即更新 Gemini。更换域名或隧道提供者时建议同步轮换。`--autostart` 安装或更新登录任务并执行体检。`--no-autostart` 跳过安装。见[前台启动与自启](autostart.md)。

## 旧部署和多实例

旧版 `config.json` 及手工任务不会被新向导接管。需要并行试用时，先设置新的目录，例如 PowerShell 中的 `$env:GEMINI_CONNECTORS_HOME = "$HOME\.gemini-connectors-test"` 或终端中的 `export GEMINI_CONNECTORS_HOME="$HOME/.gemini-connectors-test"`。再执行 `init --port 9876 --mode manual --no-autostart`。每次启动、体检和卸载都使用相同的目录变量。

域名、隧道凭据、路径、监听端口和登录任务应按设备独立使用。迁移时先验证新实例，再切换客户端。不要将旧凭据文件直接复制给另一用户。

## 排错速查

先区分正常拒绝和真正的故障。普通 `/mcp` 返回 401 是预期结果。只有体检里的 MCP 握手、工具清单也通过，才能确认私密入口有效。无需把完整地址放进浏览器或命令行测试。

| 现象 | 可能原因和下一步 |
| --- | --- |
| 本机连接失败，8765 已占用 | 在 Windows 运行 `Get-NetTCPConnection -LocalPort 8765 -State Listen`，macOS 运行 `lsof -nP -iTCP:8765 -sTCP:LISTEN`。确认占用者。不要直接结束未知进程。个人实例可用 `init --port 9876 --autostart`，Cloudflare 或自有反代同步改回源端口。团队默认使用 8765，先联系管理员 |
| 重启后断开 | 先登录安装时的账号，等待隧道启动。[检查登录任务和日志](autostart.md#查状态与日志)。托管模式应有 server 和 tunnel 两个 Running |
| 隧道 Token 失效 | 让管理员检查隧道和副本，领取当前凭据。重跑对应 `init`，选择不沿用旧隧道凭据，保留受保护路径。若路径本身也泄露，按[安全说明](../../SECURITY.md#泄露处置)另行轮换 |
| [401](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-401/) | 普通入口拒绝访问正常。若提示实例校验失败，检查回源端口、挑战头、旧服务或 Cloudflare Access 拦截。若私密请求返回 401，检查路径轮换和代理是否保留完整路径 |
| [403](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-403/) | 访问被拒。按请求时间和 Ray ID 查看 Cloudflare 安全事件、WAF 和 Access 策略，再查服务端 Origin 校验。不要为排错全局关闭防护 |
| 421 | 回源 Host 与 `allowed_hosts` 不符。核对实际域名，修正反代 Host 或重跑向导，不使用通配符 |
| 502 | 边缘到源站链路异常。若隧道已连接，优先检查本机服务、HTTP 与 HTTPS 选择及回源端口 |
| [524](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-5xx-errors/error-524/) | 已连接源站，但响应或写入超时。检查机器负载和耗时任务，缩小请求范围。写操作先核实是否已生效，再决定是否重试 |
| [530](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-5xx-errors/error-530/) | Cloudflare 无法解析源站。记录页面内的 1XXX 子码，核对 DNS 代理、CNAME 目标、隧道路由和在线副本 |
| 返回登录页、跳转或工具不符 | 检查边缘登录拦截、域名所属、隧道客户端版本与运行实例。禁止代理改写路径，确认配置后重启并刷新工具 |
| 体检通过但 Gemini 没有入口 | 核对[账号条件与接入步骤](../../README.md#接入-gemini)。用 `@` 选择已连接的应用后再发只读请求 |

域名生效可能需要时间。运行 `doctor --wait 60` 进行限时重试。反馈问题只提供失败检查项、时间和状态码，隐藏地址、凭据和工作区内容。
