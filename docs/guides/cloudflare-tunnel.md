# 隧道配置与命令参考

收到专属域名和凭据时请直接看[员工手册](team-onboarding.md)。下文从代码仓根目录运行，macOS / Linux 将 `.\scripts\setup.ps1` 替换成 `sh scripts/setup.sh`。

## 公网入口

| `init --mode` | 前提 | 向导完成的工作 |
| --- | --- | --- |
| `cloudflare-token` | 管理员已在 Cloudflare 远程托管隧道配置路由和代理 CNAME | 发现已有 cloudflared，或按需从[官方稳定版](https://github.com/cloudflare/cloudflared/releases)下载便携文件到用户目录的 `bin`，核对 SHA-256，保存专属 Token |
| `tailscale-funnel` | 安装并登录 [Tailscale](https://tailscale.com/docs/features/tailscale-funnel)，开启 MagicDNS、HTTPS 与 Funnel 权限 | 从 `tailscale status --json` 读取本机 DNSName，使用 `tailscale funnel http://127.0.0.1:8765` 前台映射到 HTTPS。不要重复使用 `--bg` |
| `ngrok` | 安装 [ngrok CLI](https://ngrok.com/download)，准备账号固定域名和 Authtoken | 使用 ngrok HTTP 隧道，关闭本地请求检查，另生成配置目录内的 `scripts/start-ngrok.ps1` 或 `scripts/start-ngrok.sh`，可单独前台启动隧道 |
| `manual` | 自有 HTTPS 反代，或仅本机使用 | 只管理本机服务和 Host 白名单。域名留空则只做本机验证，不输出 Gemini URL |

公网域名示例为 `mcp-alice-win.example.com`，只填写域名。反向代理回源至 `http://127.0.0.1:8765`，保留完整路径，转发 GET、POST、MCP 协议头、`X-Connector-Challenge` 请求头和 `X-Connector-Proof` 响应头。不要缓存、记录私密路径或强制跳转登录。Host 可以保留公网域名或改写为回环地址。服务对未授权请求返回 `401`。

Cloudflare 用户可按[管理员手册](team-admin.md)自行创建一条隧道。向导只接受单条 Tunnel Token，运行时用进程环境传入，不调用系统服务安装。若当前架构没有便携产物或 GitHub 访问受限，请安装可信来源的 cloudflared 并加入 PATH。

首次使用 Funnel 时，如需打开授权页面，先在本机终端按 [Funnel 指南](https://tailscale.com/docs/reference/tailscale-cli/funnel)完成授权。授权完成后退出手动映射，让登录任务独占该端口。请先确认机器上没有其他服务占用同一 Funnel 地址。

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

## 体检不通过

| 结果 | 检查 |
| --- | --- |
| 本机无法连接 | 服务是否已启动、端口是否冲突，运行 `autostart status` |
| 普通 `/mcp` 返回 401 但实例校验失败 | 请求到达了其他实例、反代过滤挑战头或服务仍在使用旧配置 |
| 受保护请求返回 401 / 403 | 完整地址、来源限制、边缘访问策略和厂商配额 |
| 421 | 回源 Host 与 `allowed_hosts` 是否完全匹配，不要用通配符 |
| 502 / 530 | 隧道客户端、DNS、代理记录、端口和 TLS 证书 |
| 返回网页、重定向或工具清单不符 | 禁止代理改写路径，检查登录拦截、客户端版本和运行实例，重启后重试 |

域名生效可能需要时间。运行 `doctor --wait 60` 进行限时重试。完整地址只能交给预期的 Gemini 应用。
