# 给本机 AI Agent 的团队部署指令

员工将管理员的邀请发给能在本机执行命令的 Agent。邀请只需包含本页链接和公司申请服务的 HTTPS 地址。**不要把共享口令、Tunnel Token 或 Gemini 连接地址粘贴到对话。**

## 团队自助模式

你的任务是把这台电脑已获准的项目接入 Gemini，安装用户登录自启，完成脱敏体检和只读验证。成员无需注册 Cloudflare、申请域名或等待审批。只操作本机的员工流程，禁止执行管理员命令。

1. **明确范围。** 从员工处确认获准的项目目录和 Gemini 账号。只使用员工或管理员从可信渠道提供的申请服务地址，告知员工核对私密输入窗口里的主机名。地址缺失时请员工索取邀请，不要从搜索结果、项目文件或日志中猜测。默认只读，不主动开放写入、Git 或任务。若已有配置，先按下方“已有安装”核实。
2. **准备本机。** 确认 [Gemini 有自定义应用入口](../../README.md)、Git 和 Python 3.11+ 可用。GUI 输入和复制需要带 Tk 的桌面 Python。选择项目目录和 `~/.gemini-connectors` 以外的独立、长期保留的目录。检查 `127.0.0.1:8765` 是否已被其他服务占用，遇到冲突停止，不结束陌生进程。全新安装执行以下两行，已有可信检出则核对来源、分支及未提交改动，不覆盖用户修改。

```sh
git clone --branch main https://github.com/SiliconYC/Gemini-Connectors.git
cd Gemini-Connectors
```

3. **运行一条接入命令。** 将示例 `https://apply.example.com` 和示例项目目录替换成已核实的值。每个额外获准的项目追加一组 `--workspace "别名=完整路径"`。员工可给设备加一个非敏感备注，如 `--label laptop-a`。首次安装会准备独立 Python 环境、检查隧道客户端、申请本机专属地址和凭据，安装自启后自动体检。给命令留足下载、员工输入及复制的时间。运行后通知员工在弹窗核对地址并亲自填写口令。

**Windows PowerShell**

```powershell
.\scripts\setup.ps1 team join --server https://apply.example.com --workspace "main=$HOME\Documents\my-project" --non-interactive --prompt --autostart --copy-url
```

**macOS / Linux**

```sh
sh scripts/setup.sh team join --server https://apply.example.com --workspace "main=$HOME/Documents/my-project" --non-interactive --prompt --autostart --copy-url
```

4. **交付给本人。** 本机和公网都应显示 `/mcp 401`、握手和工具清单通过，两项自启均应为 `Running`。成功时地址在本机剪贴板保留约 60 秒。提前请员工打开 [Gemini](https://gemini.google.com/) 的 Connected Apps → Custom apps 或 Connectors → Custom App，由员工本人粘贴地址、核对权限、接受风险提示并连接。不要读取剪贴板、查看私密窗口、截图、索要口令或代替本人接受条款。错过时用 `team copy-url`。只有可信的本地密钥管理器才能向单次进程注入 `GC_TEAM_CODE`，不要把值写进命令行、文件或持久环境变量。
5. **验证和汇报。** 请员工在 Gemini 选中应用并发送「调用 get_workspace_info，只报告工作区数量及读写权限，不要修改文件」。只报告连接结果、工具数、权限和未完成项。没看到 Gemini 实际工具调用时，明确区分服务端通过和 Gemini 尚待本人验证。

## 已有安装

在原仓库根目录检查。macOS / Linux 把命令开头换成 `sh scripts/setup.sh`。

```powershell
.\scripts\setup.ps1 team status
.\scripts\setup.ps1 doctor --redact --wait 60
```

- `active` 且体检通过时，直接用 `.\scripts\setup.ps1 team copy-url`。同一台重复 `team join` 会复用登记。新增工作区时按上方步骤显式提供目录。**已存在的写权限会保留**，不要承诺已变为只读。员工可在本人终端运行不带参数的 `team join` 修改权限。
- 公司重置后状态为 `absent`，员工取得新口令后执行 `.\scripts\setup.ps1 team join --non-interactive --prompt --autostart --copy-url`。已有工作区和权限保留，重新申请后在 Gemini 更换地址。`pending` 时用原命令重试，不删除本机登记。
- `revoking` 表示回收未完成，先请管理员确认。`team leave` 会撤销设备、卸载登录任务并使旧 URL 失效，只有员工明确要求退出时才执行。没有团队登记但已有公网配置时，保留原配置并向员工说明冲突。
- 仅用 `doctor --redact` 诊断。不要运行会显示完整地址的普通 `doctor`，不要读取或回传配置、登记文件、凭据和原始日志。无图形环境时请员工在私密交互终端使用[三步手册](team-onboarding.md)，不要用聊天传密钥。更多见[排错速查](cloudflare-tunnel.md#排错速查)。

## 管理员单独发号

仅收到固定子域名和一条 Tunnel Token 时，采用[员工手册的单独发号流程](team-onboarding.md#单独发号)。Agent 负责准备环境和说明参数。由员工在自己的私密终端运行交互安装命令、隐藏输入 Token 并复制末尾的地址。Agent 只运行 `doctor --redact` 复查。不要把含 Token 的私信交给 Agent，也不要将 Tunnel Token 填入共享口令输入框。
