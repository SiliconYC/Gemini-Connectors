# 团队管理员手册

## 一个域名，多台设备

用一个已在 Cloudflare 托管的域名给 5～20 位受信任成员分配地址。每台设备独占一个子域名、一条远程托管隧道和一个 Tunnel Token。员工无需管理员账号、API Token 或 DNS 权限。

| 成员与设备 | 隧道 | 子域名 |
| --- | --- | --- |
| alice / win | `easy-toolbox-alice-win` | `mcp-alice-win.example.com` |
| alice / mac | `easy-toolbox-alice-mac` | `mcp-alice-mac.example.com` |
| bob / win | `easy-toolbox-bob-win` | `mcp-bob-win.example.com` |

同一成员的第二台同系统设备可用 `alice-2`。同一隧道的多个副本会接到同一地址的流量，不要把同一 Token 发给两个人。可登记成员、设备、域名、隧道 ID 和吊销状态，表中不要保存 Token 或 Gemini URL。

**不要向公网陌生人提供领号服务。** 受领者能把自己的设备接入你的域名，接收经该域名转发的请求。滥用可能影响整个域名的信誉，域内应用共享的 Cookie 也可能被送到子域名。建议使用独立域名，不与登录系统共用宽域 Cookie。管理员能改变回源，员工也必须信任管理员。

## 准备一次

管理员准备 [Git](https://git-scm.com/downloads) 与 [Python 3.11+](https://www.python.org/downloads/)。确认公司允许接入选定的 Gemini 账号，成员能看到添加自定义应用入口。管理员只需要检出脚本，无需在管理员电脑启动成员的隧道。

```sh
git clone --branch main https://github.com/SiliconYC/Gemini-Connectors.git
cd Gemini-Connectors
```

在 [Cloudflare 控制台](https://dash.cloudflare.com/)选定托管域名。在该区域的概览页核对 Zone ID 和所属 Account ID。为脚本专建限权 API Token，只授权目标账号和目标区域。管理员账号凭据、设备专属 Tunnel Token、成员本机生成的 Gemini URL 是三种不同的凭据。只需私发中间一种。

## 用脚本发号

脚本仅用 Python 3.11+ 标准库，在仓库根目录运行，员工向导不会加载它。按 [Cloudflare 官方步骤](https://developers.cloudflare.com/tunnel/get-started/) 创建限定目标账户和区域的 API Token，只授予 **Account → Cloudflare Tunnel → Edit** 与 **Zone → DNS → Edit**。按提示输入 Account ID、Zone ID 和主域名，主域名只写域名，例如 `example.com`。每次处理一台设备，成员标识可用 `alice`，系统填 `win`、`mac` 或 `linux`。

**Windows PowerShell**

```powershell
$member = Read-Host 'Member'
$device = Read-Host 'OS (win/mac/linux)'
$env:CF_ACCOUNT_ID = Read-Host 'Account ID'
$env:CF_ZONE_ID = Read-Host 'Zone ID'
$env:CF_DOMAIN = Read-Host 'Domain'
try {
    $env:CF_API_TOKEN = [Net.NetworkCredential]::new('', (Read-Host 'API Token' -AsSecureString)).Password
    py -3 scripts/admin/cf_provision_member.py --member $member --os $device
} finally {
    Remove-Item Env:CF_API_TOKEN, Env:CF_ACCOUNT_ID, Env:CF_ZONE_ID, Env:CF_DOMAIN -ErrorAction SilentlyContinue
}
```

**macOS / Linux**

从 Bash 或 zsh 复制整个命令块。临时变量只存在于 Bash 子进程。

```bash
bash -c '
  set -e
  read -r -p "Member: " member
  read -r -p "OS (win/mac/linux): " device
  read -r -p "Account ID: " CF_ACCOUNT_ID
  read -r -p "Zone ID: " CF_ZONE_ID
  read -r -p "Domain: " CF_DOMAIN
  read -r -s -p "API Token: " CF_API_TOKEN
  echo
  export CF_ACCOUNT_ID CF_ZONE_ID CF_DOMAIN CF_API_TOKEN
  python3 scripts/admin/cf_provision_member.py --member "$member" --os "$device"
'
```

- `--member` 使用小写字母、数字和中划线。脚本从 Git 的 `origin` 获取仓库地址，默认分支为 `main`。使用源码压缩包时，给发号命令追加 `--repo https://github.com/SiliconYC/Gemini-Connectors.git`。
- 脚本核对同名隧道和 DNS，缺失时创建。只将成员域名回源至 `http://127.0.0.1:8765`，其他请求返回 404。DNS 使用代理 CNAME，目标为隧道 ID 加 `.cfargotunnel.com`。[API 创建流程](https://developers.cloudflare.com/tunnel/get-started/)
- 成功后终端输出一份私信模板。核对收件人，通过受信任私聊发给本人，附上[员工三步手册](team-onboarding.md)。不要在共享屏幕、录屏、CI 或开启终端转录的环境运行。
- 请成员确认体检的本机、公网和登录任务通过，并完成 Gemini 只读验证。管理员只核对隧道显示 Healthy、路由和 CNAME 匹配，**无需代收 Gemini 完整 URL**。
- 同一成员和系统重跑会复用一致的资源，重新读取当前 Token。发现域名、路由或归属冲突时停止。网络中断后先在控制台核对已完成步骤。新隧道若没有可读取的配置，按下文补齐专属路由再重跑，切勿覆盖其他应用。

## 网页发号

1. 在 Cloudflare 的 Tunnels 页面创建 Cloudflared 隧道，按上表命名。选择远程管理，在 Overview → Tunnel token 复制该隧道的 Token。不要下发账号 API Token 或系统服务安装命令。
2. 在 Routes 添加 Published application，使用唯一子域名、空路径和 `http://127.0.0.1:8765`。检查同名代理 CNAME。若要求先连接客户端，先私发 Token 并请成员运行安装，随后补齐路由，让成员重跑 `doctor`。
3. 把域名、专属 Token 和以下两行私发给成员。把示例子域名换成成员的实际完整域名。macOS/Linux 将第二行开头的 PowerShell 调用换成 `sh ./Gemini-Connectors/scripts/setup.sh`，保留后面的选项。

```powershell
git clone --branch main https://github.com/SiliconYC/Gemini-Connectors.git Gemini-Connectors
powershell.exe -NoProfile -File .\Gemini-Connectors\scripts\setup.ps1 init --mode cloudflare-token --domain mcp-alice-win.example.com --autostart
```

## 离职、换机与泄露

**吊销会立即中断访问并删除 DNS 与隧道，无二次确认。** 在发号步骤的同一命令块内，只替换运行 Python 的那一行，再整体运行。输入要回收的准确成员标识、系统和原域名。Windows 使用第一段，macOS / Linux 使用第二段。

```powershell
py -3 scripts/admin/cf_provision_member.py --member $member --os $device --revoke
```

```bash
python3 scripts/admin/cf_provision_member.py --member "$member" --os "$device" --revoke
```

脚本核对专属路由，轮换凭据、删除匹配的 DNS、断开副本并删除隧道。已不存在时可安全重跑。若请求中断，应分别核查记录、连接和隧道是否仍存在。

网页操作时，先按[官方凭据指南](https://developers.cloudflare.com/tunnel/reference/tunnel-tokens/)轮换并断开现有副本。仅轮换无法中止已连接的客户端。再删除该成员的 DNS 和专属隧道。请成员移除 Gemini 应用、卸载本机自启。换机时领取新凭据并生成新的受保护路径。
