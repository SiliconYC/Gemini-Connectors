# 团队管理员手册

小团队建议一次部署自助申请服务。之后只共享一份邀请和一个公司口令。员工或其本机 Agent 自行申请，无需公司审批或 Cloudflare 账号。若你希望手工给每位成员签发固定子域名，可直接去[单独发号](#单独发号)。

## 一次部署

使用已在 Cloudflare 激活的域名，建议选专用域名，不与登录业务共用宽域 Cookie。确认 [Workers 与 SQLite Durable Objects 配额](https://developers.cloudflare.com/durable-objects/platform/pricing/)，以及成员能访问该账号的 `workers.dev` 地址。准备 Git、带 Tk 的 Python 3.11+。只在可信管理机操作，命令均在仓库根目录执行。macOS / Linux 将 `.\scripts\setup.ps1` 替换成 `sh scripts/setup.sh`。

```sh
git clone --branch main https://github.com/SiliconYC/Gemini-Connectors.git
cd Gemini-Connectors
```

在 [Cloudflare 控制台](https://dash.cloudflare.com/) 的 API Tokens 页面创建两条不同的限权凭据。不要使用 Global API Key。

| 用途 | 最小授权 | 存放与使用方式 |
| --- | --- | --- |
| 部署 `GC_DEPLOY_TOKEN` | 目标账户 Workers Scripts → Edit | 只在部署进程使用，建议设短有效期。能改 Worker，必须按管理密钥保护 |
| 发号 `GC_PROVISION_TOKEN` | 目标账户 Cloudflare Tunnel → Edit 及目标区域 DNS → Edit | 保存在 Worker Secret。需长期有效，失效后无法签发和回收。DNS 权限覆盖整个区域，隧道权限覆盖账户 |

将示例域名替换为自己托管的区域，按提示分两次在本机输入。首次部署会使用现有 Workers 子域或为未启用的账户创建一个，创建随机名称的 Worker、SQLite 登记表和初始口令。程序使用 Cloudflare REST API，无需安装 Node 或 Wrangler。不要开启录屏、请求体日志、终端转录。

```powershell
.\scripts\setup.ps1 admin deploy --domain example.com --prompt
.\scripts\setup.ps1 admin doctor
```

`doctor` 核对管理身份、发号凭据读取权限和本机口令摘要。仅更新已部署程序时运行 `.\scripts\setup.ps1 admin deploy --keep-runtime --prompt`，只需要新的短期部署凭据，沿用[原有保密绑定](https://developers.cloudflare.com/workers/configuration/multipart-upload-metadata/)。若需更换发号凭据，去掉 `--keep-runtime`，输入两条有效凭据，验证后撤销旧的发号凭据。

## 给同事的两样东西

1. 执行 `.\scripts\setup.ps1 admin invite save`。把生成的 `~/.gemini-connectors/admin/team-invite.md` 内容私发给同事，或执行 `.\scripts\setup.ps1 admin invite copy` 复制。邀请包含公司申请服务地址和[本机 Agent 操作说明](team-agent.md)，不含口令。员工只需把邀请和获准的项目目录交给其本机 Agent。
2. 执行 `.\scripts\setup.ps1 admin code copy`。在 60 秒内将口令粘贴到公司密码管理器的一条共享记录中，仅允许在职团队成员读取。没有共享密码库时使用受信任的端到端加密渠道单独传递。不要把口令与邀请放进同一条消息，不要把口令交给聊天机器人。本人可随时重新复制。详见[员工三步手册](team-onboarding.md)。

**持有口令的人就能申请**，没有人员验证。员工不必保留口令来维持连接。每台设备分配一个随机子域名、一条专用隧道和独立 Tunnel Token，只转发到 `http://127.0.0.1:8765`。设备备注由员工输入，仅供辨认。每个部署最多登记 30 台，每小时最多 20 台新设备，连续输错 5 次后该来源短时限流。签发或管理服务临时离线时，已连通的 MCP 流量仍通过各自隧道直达。

## 换口令、离职和紧急重置

| 需要做什么 | 在管理机上执行 | 影响 |
| --- | --- | --- |
| 查现有口令 | `.\scripts\setup.ps1 admin code copy` | 核对线上摘要并复制，不打印 |
| 更换申请口令 | `.\scripts\setup.ps1 admin code rotate` | 旧口令立即停止发号，复制新口令后更新密码库。已有连接不变 |
| 查设备 | `.\scripts\setup.ps1 admin devices` | 查看完整设备编号、备注和状态。员工运行 `team status` 可核对自己的编号 |
| 只撤销一台 | `.\scripts\setup.ps1 admin device revoke <设备编号>` | 替换占位符后执行，输入同一编号确认。知道共享口令的人仍可重新申请 |
| 全部撤销 | `.\scripts\setup.ps1 admin reset-all` | 读清清单，按提示输入 `RESET N`，N 为实际设备数。更换口令、暂停签发，逐台回收，清零后再开放 |

- **没有定期到期和自动离职回收。** 离职时移除密码库访问，旧口令仍可能被记住。要阻止再次申请，需轮换口令。要中断已连接的设备，还需撤销对应编号。管理员不会收到员工的 Gemini 地址。
- 批量重置只处理本部署清单，包括显式登记的管理员电脑，不动其他服务。每台先核对隧道、域名、回源和记录归属，[轮换凭据并断开所有连接](https://developers.cloudflare.com/tunnel/reference/tunnel-tokens/)，删除代理记录和专属隧道，再核实已消失。整个过程逐台完成，不能保证瞬间全部断开。中断时未清理的设备仍可能工作，保持暂停发号。核对 `admin devices`，解决网络、权限或资源变动后重跑 `admin reset-all` 继续。重置成功后用 `admin code copy` 更新密码库，通知同事重新申请并替换 Gemini 地址。
- 管理机本身已使用独立 Cloudflare 隧道时，可选执行 `.\scripts\setup.ps1 admin adopt-local`。仅接受本机凭据证明、同区域、专用 `easy-toolbox-<后缀>` 隧道、`mcp-<后缀>` 主机名及唯一标准回源。操作只登记，不改现有连接。此后该设备一并受重置管理。
- 隐藏输入和短时复制不能防范其他本机应用。管理状态保存于当前用户的 Windows DPAPI、macOS 登录钥匙串或 Linux 私有文件。不要复制管理目录给员工。部署 API 凭据、发号 API 凭据和内部管理凭据不属于设备重置范围。管理权限泄露时立即禁用 Worker 公网入口，撤销相关 API 凭据，审计整个授权范围，再从可信环境恢复。管理机丢失或服务不可用时，先在控制台停用申请入口，核对登记与 DNS，逐台轮换并断开，再清理确定归属的隧道和 DNS。不要按名字前缀批量删除。

## 单独发号

用一个已在 Cloudflare 托管的域名给 5～20 位受信任成员分配地址。每台设备独占一个子域名、一条远程托管隧道和一个 Tunnel Token。员工无需管理员账号、API Token 或 DNS 权限。

| 成员与设备 | 隧道 | 子域名 |
| --- | --- | --- |
| alice / win | `easy-toolbox-alice-win` | `mcp-alice-win.example.com` |
| alice / mac | `easy-toolbox-alice-mac` | `mcp-alice-mac.example.com` |
| bob / win | `easy-toolbox-bob-win` | `mcp-bob-win.example.com` |

同一成员的第二台同系统设备可用 `alice-2`。同一隧道的多个副本会接到同一地址的流量，不要把同一 Token 发给两个人。可登记成员、设备、域名、隧道 ID 和吊销状态，表中不要保存 Token 或 Gemini URL。

**不要向公网陌生人开放口令或分配域名。** 受领者能把自己的设备接入你的域名，接收经该域名转发的请求。滥用可能影响整个域名的信誉，域内应用共享的 Cookie 也可能被送到子域名。建议使用独立域名，不与登录系统共用宽域 Cookie。管理员能改变回源，员工也必须信任管理员。

### 准备单独发号

管理员准备 [Git](https://git-scm.com/downloads) 与 [Python 3.11+](https://www.python.org/downloads/)。确认公司允许接入选定的 Gemini 账号，成员能看到添加自定义应用入口。管理员只需要检出脚本，无需在管理员电脑启动成员的隧道。

```sh
git clone --branch main https://github.com/SiliconYC/Gemini-Connectors.git
cd Gemini-Connectors
```

在 [Cloudflare 控制台](https://dash.cloudflare.com/)选定托管域名。在该区域的概览页核对 Zone ID 和所属 Account ID。为脚本专建限权 API Token，只授权目标账号和目标区域。管理员账号凭据、设备专属 Tunnel Token、成员本机生成的 Gemini URL 是三种不同的凭据。只需私发中间一种。

### 用脚本发号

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

### 网页发号

1. 在 Cloudflare 的 Tunnels 页面创建 Cloudflared 隧道，按上表命名。选择远程管理，在 Overview → Tunnel token 复制该隧道的 Token。不要下发账号 API Token 或系统服务安装命令。
2. 在 Routes 添加 Published application，使用唯一子域名、空路径和 `http://127.0.0.1:8765`。检查同名代理 CNAME。若要求先连接客户端，先私发 Token 并请成员运行安装，随后补齐路由，让成员重跑 `doctor`。
3. 把域名、专属 Token 和以下两行私发给成员。把示例子域名换成成员的实际完整域名。macOS/Linux 将第二行开头的 PowerShell 调用换成 `sh ./Gemini-Connectors/scripts/setup.sh`，保留后面的选项。

```powershell
git clone --branch main https://github.com/SiliconYC/Gemini-Connectors.git Gemini-Connectors
powershell.exe -NoProfile -File .\Gemini-Connectors\scripts\setup.ps1 init --mode cloudflare-token --domain mcp-alice-win.example.com --autostart
```

### 单独发号的离职、换机与泄露

**吊销会立即中断访问并删除 DNS 与隧道，无二次确认。** 在发号步骤的同一命令块内，只替换运行 Python 的那一行，再整体运行。输入要回收的准确成员标识、系统和原域名。Windows 使用第一段，macOS / Linux 使用第二段。

```powershell
py -3 scripts/admin/cf_provision_member.py --member $member --os $device --revoke
```

```bash
python3 scripts/admin/cf_provision_member.py --member "$member" --os "$device" --revoke
```

脚本核对专属路由，轮换凭据、删除匹配的 DNS、断开副本并删除隧道。已不存在时可安全重跑。若请求中断，应分别核查记录、连接和隧道是否仍存在。

网页操作时，先按[官方凭据指南](https://developers.cloudflare.com/tunnel/reference/tunnel-tokens/)轮换并断开现有副本。仅轮换无法中止已连接的客户端。再删除该成员的 DNS 和专属隧道。请成员移除 Gemini 应用、卸载本机自启。换机时领取新凭据并生成新的受保护路径。
